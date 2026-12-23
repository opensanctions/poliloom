import {
  passage,
  terms,
  timeContent,
  entityContent,
  fact,
  statement,
  addAction,
  refineAction,
  startTimeQualifier,
} from '@/test/factories'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { screen, fireEvent, waitFor, render, within, act } from '@testing-library/react'
import { useSession } from 'next-auth/react'
import {
  mockRouterPush,
  mockRouterReplace,
  mockRouterRefresh,
  mockFetch,
  mockUseFilters,
} from '@/test/mocks'
import { EventStreamProvider } from '@/contexts/EventStreamContext'
import { mockEventSource } from '@/test/setup'
import { fetchWithAuth, getSettings } from '@/lib/api-auth'
import { PoliticianEvaluation } from './PoliticianEvaluation'
import PoliticianPage from './page'
import type { Politician, SourceResponse, SourceStatus, SourceStatusEvent } from '@/types'

vi.mock('@/lib/api-auth', () => ({
  fetchWithAuth: vi.fn(),
  getSettings: vi.fn(async () => ({ reading_language_qids: ['Q1860'] })),
}))

// --- Fixtures ---

const testSource: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const politician: Politician = {
  wikidata_id: 'Q987654',
  terms: terms({ en: 'Test Politician' }),
  sources: [testSource],
  statements: [
    statement('stmt-1', 'P569', timeContent('+1970-01-01T00:00:00Z')),
    statement('stmt-2', 'P39', entityContent('Q555'), {
      qualifiers: [startTimeQualifier('+2020-01-01T00:00:00Z')],
      entityTerms: terms({ en: 'Mayor of Test City' }),
    }),
  ],
  actions: [
    addAction('action-1', 'P19', entityContent('Q123'), {
      entityTerms: terms({ en: 'Test City' }),
      evidence: [{ source: testSource, passages: [passage('p1', 'was born in Test City')] }],
    }),
    addAction('action-2', 'P27', entityContent('Q142'), {
      entityTerms: terms({ en: 'France' }),
      evidence: [{ source: testSource, passages: [passage('p2', 'French politician')] }],
    }),
    refineAction(
      'action-3',
      'stmt-2',
      fact('P39', entityContent('Q555'), [startTimeQualifier('+2020-01-01T00:00:00Z')]),
      fact('P39', entityContent('Q555'), [startTimeQualifier('+2021-01-01T00:00:00Z')]),
      {
        evidence: [{ source: testSource, passages: [passage('p3', 'mayor since 2021')] }],
      },
    ),
  ],
}

describe('PoliticianEvaluation', () => {
  beforeEach(() => {
    mockFetch.mockImplementation(async (_url, options) =>
      Response.json(options?.method === 'PATCH' ? { errors: [] } : { wikidata_id: 'Q12345' }),
    )
  })

  it('refreshes the route only for source events affecting this politician', () => {
    const { rerender } = render(
      <PoliticianEvaluation politician={{ ...politician, sources: [], actions: [] }} />,
      {
        wrapper: EventStreamProvider,
      },
    )
    function notify(wikidata_ids: string[]) {
      const event: SourceStatusEvent = {
        type: 'source_status',
        wikidata_ids,
        source_id: testSource.id,
        status: 'done',
      }
      act(() =>
        mockEventSource.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) })),
      )
    }

    notify(['Q111111'])
    expect(mockRouterRefresh).not.toHaveBeenCalled()
    notify(['Q111111', politician.wikidata_id])
    expect(mockRouterRefresh).toHaveBeenCalledOnce()
    expect(mockFetch).not.toHaveBeenCalled()

    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    rerender(<PoliticianEvaluation politician={politician} />)
    expect(screen.getByRole('heading', { name: 'Birthplace' })).toBeVisible()
    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${testSource.id}/html`)
  })

  it('renders the politician name from terms and the wikidata id', () => {
    render(<PoliticianEvaluation politician={politician} />)

    expect(screen.getByRole('link', { name: 'Test Politician (Q987654)' })).toHaveAttribute(
      'href',
      'https://www.wikidata.org/wiki/Q987654',
    )
  })

  it('replaces the politician description with the language list and restores it on collapse', () => {
    const person = {
      ...politician,
      terms: {
        labels: { en: 'Jane Doe', ja: 'ジェーン・ドウ' },
        descriptions: { en: 'Dutch politician', ja: 'オランダの政治家' },
        aliases: {},
      },
    }
    render(<PoliticianEvaluation politician={person} />)

    const toggle = screen.getByRole('button', { name: 'Languages for Jane Doe', expanded: false })
    expect(screen.getByText('Dutch politician')).toBeVisible()
    fireEvent.click(toggle)
    expect(screen.getByRole('heading', { level: 1, name: 'Jane Doe (Q987654)' })).toBeVisible()
    expect(screen.getByText('Dutch politician')).toHaveAttribute('lang', 'en')
    expect(screen.getByText('オランダの政治家')).toBeVisible()

    fireEvent.click(toggle)
    expect(screen.queryByText('オランダの政治家')).not.toBeInTheDocument()
    expect(screen.getByText('Dutch politician')).toBeVisible()
  })

  it('shows recorded facts without decision controls when there is nothing to review', () => {
    render(<PoliticianEvaluation politician={{ ...politician, actions: [] }} />)

    expect(screen.getByText('January 1, 1970')).toBeInTheDocument()
    expect(screen.getByText(/Mayor of Test City/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Accept|Discard/ })).not.toBeInTheDocument()
  })

  it('keeps unrelated facts visible alongside proposals', () => {
    render(<PoliticianEvaluation politician={politician} />)

    expect(screen.getByText('Birth date')).toBeInTheDocument()
    expect(screen.getByText('January 1, 1970')).toBeInTheDocument()
    expect(screen.getByText('Positions')).toBeInTheDocument()
    expect(screen.getByText(/Mayor of Test City/)).toBeInTheDocument()
  })

  it('renders create and edit actions with evidence quotes', () => {
    render(<PoliticianEvaluation politician={politician} />)

    expect(screen.getByRole('heading', { name: 'Birthplace' })).toBeInTheDocument()
    expect(screen.getByText('Citizenship')).toBeInTheDocument()
    expect(screen.getByText('"was born in Test City"')).toBeInTheDocument()
    expect(screen.getByText('"French politician"')).toBeInTheDocument()
    expect(screen.getByText('January 1, 2020')).toBeInTheDocument()
    expect(
      screen.getByRole('group', { name: 'Proposed start date January 1, 2021' }),
    ).toBeInTheDocument()
  })

  it('allows users to decide actions by accepting or discarding', () => {
    render(<PoliticianEvaluation politician={politician} />)

    const acceptButton = screen.getAllByText('✓ Accept')[0]
    fireEvent.click(acceptButton)
    expect(acceptButton).toHaveAttribute('aria-pressed', 'true')

    const discardButton = screen.getAllByText('× Discard')[0]
    fireEvent.click(discardButton)
    expect(discardButton).toHaveAttribute('aria-pressed', 'true')
  })

  it('preserves local decisions when refreshed politician props arrive', () => {
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)

    const acceptButton = screen.getAllByText('✓ Accept')[0]
    fireEvent.click(acceptButton)
    rerender(<PoliticianEvaluation politician={{ ...politician }} />)

    expect(acceptButton).toHaveAttribute('aria-pressed', 'true')
  })

  it('shows "Skip politician" when no decisions and "Submit decisions & next" when decisions exist', () => {
    render(<PoliticianEvaluation politician={politician} />)

    expect(screen.getByText('Skip politician')).toBeInTheDocument()
    expect(screen.queryByText('Submit decisions & next')).not.toBeInTheDocument()

    fireEvent.click(screen.getAllByText('✓ Accept')[0])

    expect(screen.getByText('Submit decisions & next')).toBeInTheDocument()
    expect(screen.queryByText('Skip politician')).not.toBeInTheDocument()
  })

  it('submits decisions via the actions endpoint and navigates to the next politician', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(
      within(screen.getByRole('group', { name: /Proposed birthplace/ })).getByRole('button', {
        name: /✓ Accept/,
      }),
    )
    fireEvent.click(
      within(screen.getByRole('group', { name: /Proposed citizenship/ })).getByRole('button', {
        name: /× Discard/,
      }),
    )

    fireEvent.click(screen.getByText('Submit decisions & next'))

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/Q987654',
        expect.objectContaining({
          method: 'PATCH',
        }),
      )
    })

    const patchCall = mockFetch.mock.calls.find(
      (call) => typeof call[0] === 'string' && call[0] === '/api/politicians/Q987654',
    )!
    expect(JSON.parse(patchCall[1]!.body as string)).toEqual({
      actions: [
        { id: 'action-1', is_accepted: true },
        { id: 'action-2', is_accepted: false },
      ],
      skips: ['action-3'],
    })

    expect(mockFetch).toHaveBeenCalledWith('/api/politicians/claim?languages=Q1860', {
      method: 'POST',
    })
    expect(mockFetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(1)
    expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('renders without a session value during the initial Auth.js read', () => {
    // SessionProvider has no initial server session; data starts undefined at runtime.
    vi.mocked(useSession).mockReturnValue({ status: 'loading', data: undefined!, update: vi.fn() })
    render(<PoliticianEvaluation politician={politician} />)
    expect(screen.getByText('Test Politician')).toBeVisible()
    expect(mockFetch).not.toHaveBeenCalled()
  })

  it('leaves live review when publishing permissions change', () => {
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    vi.mocked(useSession).mockReturnValue({
      status: 'authenticated',
      update: vi.fn(),
      data: {
        expires: '',
        wikidata: { status: 'linked', edit: true, skipCaptcha: false, blocked: false },
      },
    })
    rerender(<PoliticianEvaluation politician={politician} />)
    expect(mockRouterReplace).toHaveBeenCalledWith('/setup')
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    expect(mockFetch).not.toHaveBeenCalled()
  })

  describe('loss of access on a review request', () => {
    const replace = vi.fn()
    beforeEach(() => vi.stubGlobal('location', { replace }))
    afterEach(() => vi.unstubAllGlobals())

    it('sends an expired session to login without retrying the submission', async () => {
      mockFetch.mockResolvedValueOnce(new Response(null, { status: 401 }))
      render(<PoliticianEvaluation politician={politician} />)
      fireEvent.click(screen.getAllByText('✓ Accept')[0])
      fireEvent.click(screen.getByText('Submit decisions & next'))
      await waitFor(() => expect(replace).toHaveBeenCalledWith('/login'))
      expect(mockFetch).toHaveBeenCalledTimes(1)
    })

    it('does not redirect for ordinary backend errors', async () => {
      mockFetch.mockResolvedValueOnce(
        Response.json(
          { message: 'Unavailable' },
          { status: 503, statusText: 'Service Unavailable' },
        ),
      )
      render(<PoliticianEvaluation politician={politician} />)
      fireEvent.click(screen.getByText('Skip politician'))
      expect(await screen.findByRole('alert')).toHaveTextContent('Service Unavailable')
      expect(replace).not.toHaveBeenCalled()
    })

    it('goes to setup if the next claim is refused after a successful submission', async () => {
      mockFetch
        .mockResolvedValueOnce(Response.json({ success: true, errors: [], message: 'OK' }))
        .mockResolvedValueOnce(Response.json({ code: 'review-paused' }, { status: 403 }))
      render(<PoliticianEvaluation politician={politician} />)
      fireEvent.click(screen.getAllByText('✓ Accept')[0])
      fireEvent.click(screen.getByText('Submit decisions & next'))
      await waitFor(() => expect(replace).toHaveBeenCalledExactlyOnceWith('/setup'))
      expect(mockFetch).toHaveBeenCalledTimes(2)
      expect(mockRouterRefresh).not.toHaveBeenCalled()
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })
  })

  it('skips all undecided actions when skipping the politician', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(screen.getByText('Skip politician'))

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/Q987654',
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({
            actions: [],
            skips: ['action-1', 'action-2', 'action-3'],
          }),
        }),
      )
      expect(mockFetch).toHaveBeenCalledWith('/api/politicians/claim?languages=Q1860', {
        method: 'POST',
      })
      expect(mockFetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(
        1,
      )
      expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345')
    })
  })

  it('uses current language and country filters when claiming after submission', async () => {
    mockUseFilters.mockReturnValue({
      languageQids: ['Q1860', 'Q188'],
      countryQids: ['Q30'],
      setCountries: vi.fn(),
    })

    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit decisions & next'))

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/claim?languages=Q1860&languages=Q188&countries=Q30',
        { method: 'POST' },
      )
    })
  })

  it('submits the current action IDs when a second citation joins a decided proposal', async () => {
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByRole('button', { name: '✓ Accept', description: /birthplace/ }))
    const citation = { ...politician.actions[0], id: 'new-citation' }
    rerender(
      <PoliticianEvaluation
        politician={{ ...politician, actions: [...politician.actions, citation] }}
      />,
    )
    fireEvent.click(screen.getByText('Submit decisions & next'))
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalled())
    expect(mockFetch).toHaveBeenCalledWith(
      '/api/politicians/Q987654',
      expect.objectContaining({
        method: 'PATCH',
        body: JSON.stringify({
          actions: [
            { id: 'action-1', is_accepted: true },
            { id: 'new-citation', is_accepted: true },
          ],
          skips: ['action-2', 'action-3'],
        }),
      }),
    )
  })

  it('retries only the next claim after decisions were saved', async () => {
    mockFetch
      .mockResolvedValueOnce(Response.json({ success: true, errors: [], message: 'OK' }))
      .mockResolvedValueOnce(new Response(null, { status: 503, statusText: 'Unavailable' }))
    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByText('Skip politician'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable')
    fireEvent.click(await screen.findByRole('button', { name: 'Next politician' }))
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockFetch.mock.calls.map(([, options]) => options?.method)).toEqual([
      'PATCH',
      'POST',
      'POST',
    ])
  })

  it('shows decision errors and waits for an explicit next', async () => {
    const result = {
      success: false,
      message: 'Recorded 0 decisions or skips',
      errors: ['Action action-1 is not pending'],
    }
    mockFetch.mockResolvedValueOnce(Response.json(result))

    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit decisions & next'))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(result.errors[0])
    })
    expect(mockRouterPush).not.toHaveBeenCalled()
    expect(screen.queryByText('Submit decisions & next')).not.toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: 'Next politician' }))
    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/api/politicians/claim?languages=Q1860', {
        method: 'POST',
      })
      expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345')
    })
  })

  it('requires confirmed reading languages before a direct link claims work', async () => {
    vi.mocked(getSettings).mockResolvedValueOnce({
      tutorial_completed: true,
      reading_language_qids: null,
    })
    await expect(PoliticianPage({ params: Promise.resolve({ qid: 'Q123' }) })).rejects.toThrow(
      'Redirect to /',
    )
    expect(fetchWithAuth).not.toHaveBeenCalled()
  })

  it('keeps the review on a same-QID refresh and resets it on QID navigation', async () => {
    const loadPage = (data: Politician) => {
      vi.mocked(fetchWithAuth).mockResolvedValueOnce(Response.json(data))
      return PoliticianPage({ params: Promise.resolve({ qid: data.wikidata_id }) })
    }
    const { rerender, unmount } = render(await loadPage(politician))
    fireEvent.click(screen.getAllByRole('button', { name: '✓ Accept' })[0])

    rerender(await loadPage(politician))
    expect(screen.getByRole('button', { name: 'Submit decisions & next' })).toBeVisible()

    rerender(await loadPage({ ...politician, wikidata_id: 'Q111111' }))
    expect(screen.getByRole('button', { name: 'Skip politician' })).toBeVisible()
    unmount()

    expect(mockFetch).not.toHaveBeenCalled()
    expect(mockRouterPush).not.toHaveBeenCalled()
  })

  it('allows skipping while sources are processing without actions', async () => {
    const processing: Politician = {
      ...politician,
      sources: [{ ...testSource, status: 'processing' }],
      actions: [],
    }
    render(<PoliticianEvaluation politician={processing} />)

    expect(
      screen.queryByText(
        'Source ingestion is in progress. Review items will appear automatically.',
      ),
    ).not.toBeInTheDocument()
    const skip = screen.getByRole('button', { name: 'Skip politician' })
    expect(skip).not.toBeDisabled()
    fireEvent.click(skip)

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/Q987654',
        expect.objectContaining({ method: 'PATCH' }),
      )
    })
  })

  it.each<[SourceStatus, number | null, string]>([
    ['browser_error', null, 'Browser error'],
    ['internal_error', null, 'Internal error'],
    ['invalid_content', 200, 'No readable content'],
    ['fetch_error', 503, 'Could not load page (HTTP 503)'],
    ['fetch_error', 404, 'Could not load page (HTTP 404)'],
    ['fetch_error', null, 'Could not load page'],
  ])('labels %s with HTTP code %s on the failed source only', (status, code, label) => {
    const failed = {
      ...testSource,
      id: 'failed',
      url: 'https://example.org/failed',
      status,
      http_status_code: code,
    }
    render(<PoliticianEvaluation politician={{ ...politician, sources: [testSource, failed] }} />)

    expect(screen.getByText(label)).toBeVisible()
    expect(
      screen.getByRole('button', { name: 'View source', description: failed.url }),
    ).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Skip politician' })).toBeEnabled()
    fireEvent.click(screen.getAllByRole('button', { name: '✓ Accept' })[0])
    expect(screen.getByRole('button', { name: 'Submit decisions & next' })).toBeEnabled()
  })

  it('lets the user open an archive after enrichment fails', () => {
    const failed: SourceResponse = { ...testSource, status: 'enrichment_error' }
    render(<PoliticianEvaluation politician={{ ...politician, sources: [failed], actions: [] }} />)

    expect(screen.getByText('Enrichment failed')).toBeVisible()
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View source' }))
    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${failed.id}/html`)
  })

  it('does not switch the open proposal when an added source finishes processing', async () => {
    const added = { ...testSource, id: 'new', url: 'https://example.org/' }
    const processing: SourceResponse = { ...added, status: 'processing' }
    mockFetch.mockResolvedValueOnce(Response.json(processing, { status: 202 }))
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add source' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Source URL' }), {
      target: { value: added.url },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(mockRouterRefresh).toHaveBeenCalledOnce())
    expect(mockFetch).toHaveBeenCalledExactlyOnceWith(
      '/api/politicians/Q987654',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ url: added.url }) }),
    )
    rerender(
      <PoliticianEvaluation politician={{ ...politician, sources: [testSource, processing] }} />,
    )
    expect(screen.getByText('Processing')).toBeVisible()
    const proposal = within(screen.getByRole('group', { name: /Proposed citizenship/ }))
    fireEvent.click(proposal.getByRole('button', { name: 'View passage' }))
    const archive = screen.getByTitle('Source')
    rerender(<PoliticianEvaluation politician={{ ...politician, sources: [testSource, added] }} />)
    expect(screen.queryByText('Processing')).not.toBeInTheDocument()
    expect(screen.getByTitle('Source')).toBe(archive)
    expect(screen.getByRole('mark')).toHaveTextContent('French politician')
  })

  it('updates highlights for the selected proposal when another source finishes ingesting', () => {
    const otherSource: SourceResponse = {
      ...testSource,
      id: 'archived-2',
      url: 'https://example.org/',
    }
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByRole('button', { name: 'View source' }))
    fireEvent.mouseEnter(screen.getByRole('group', { name: /Proposed citizenship/ }))
    expect(screen.getByRole('mark')).toHaveTextContent('French politician')
    const added = {
      ...politician.actions[1],
      id: 'new-citation',
      evidence: [
        { source: testSource, passages: [passage('p4', 'Citizen of France', 4)] },
        { source: otherSource, passages: [passage('p5', 'French national')] },
      ],
    }
    rerender(
      <PoliticianEvaluation
        politician={{
          ...politician,
          sources: [testSource, otherSource],
          actions: [...politician.actions, added],
        }}
      />,
    )

    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${testSource.id}/html`)
    expect(screen.getAllByRole('mark').map((mark) => mark.textContent)).toEqual([
      '"French politician"',
      '"Citizen of France"',
    ])
  })
})

describe('PoliticianEvaluation - no next politician', () => {
  beforeEach(() => {
    mockFetch
      .mockResolvedValueOnce(Response.json({ errors: [] }))
      .mockResolvedValueOnce(Response.json({ wikidata_id: null }))
  })

  it('returns home on submit when no next politician is available', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit decisions & next'))

    await waitFor(() => {
      expect(mockRouterPush).toHaveBeenCalledWith('/?empty=1')
    })
  })

  it('skips all pending actions when skipping with no next politician', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(screen.getByText('Skip politician'))

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/Q987654',
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({
            actions: [],
            skips: ['action-1', 'action-2', 'action-3'],
          }),
        }),
      )
      expect(mockRouterPush).toHaveBeenCalledWith('/?empty=1')
    })
  })
})
