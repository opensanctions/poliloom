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
import { fetchWithAuth } from '@/lib/api-auth'
import { PoliticianEvaluation } from './PoliticianEvaluation'
import PoliticianPage from './page'
import type { Politician, SourceResponse, SourceStatus, SourceStatusEvent } from '@/types'

vi.mock('@/lib/api-auth', () => ({ fetchWithAuth: vi.fn() }))
vi.mock('@/lib/filters', () => ({ resolveLanguageQids: async () => [] }))

const mockUseEventStream = vi.fn()
vi.mock('@/contexts/EventStreamContext', () => ({
  useEventStream: (...args: unknown[]) => mockUseEventStream(...args),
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

function mockApiResponse(body: unknown, ok = true) {
  return Promise.resolve({ ok, json: async () => body } as Response)
}

function notifySource(
  source: Pick<SourceResponse, 'id' | 'status' | 'http_status_code'>,
  wikidataIds = [politician.wikidata_id],
) {
  const handler = mockUseEventStream.mock.calls.findLast(
    ([eventType]) => eventType === 'source_status',
  )?.[1] as (event: SourceStatusEvent) => Promise<void>
  return act(async () => {
    await handler({
      type: 'source_status',
      wikidata_ids: wikidataIds,
      source_id: source.id,
      status: source.status,
      http_status_code: source.http_status_code,
    })
  })
}

describe('PoliticianEvaluation', () => {
  beforeEach(() => {
    mockFetch.mockImplementation((_url, options) => {
      if (options?.method === 'PATCH') {
        return mockApiResponse({ success: true, message: 'OK', errors: [] })
      }
      if (options?.method === 'POST') {
        return mockApiResponse({ wikidata_id: 'Q12345' })
      }
      return mockApiResponse(politician)
    })
  })

  it('renders the politician name from terms and the wikidata id', () => {
    render(<PoliticianEvaluation politician={politician} />)

    expect(screen.getByRole('link', { name: 'Test Politician (Q987654)' })).toHaveAttribute(
      'href',
      'https://www.wikidata.org/wiki/Q987654',
    )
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

  it('shows "Skip Politician" when no decisions and "Submit Decisions & Next" when decisions exist', () => {
    render(<PoliticianEvaluation politician={politician} />)

    expect(screen.getByText('Skip Politician')).toBeInTheDocument()
    expect(screen.queryByText('Submit Decisions & Next')).not.toBeInTheDocument()

    fireEvent.click(screen.getAllByText('✓ Accept')[0])

    expect(screen.getByText('Submit Decisions & Next')).toBeInTheDocument()
    expect(screen.queryByText('Skip Politician')).not.toBeInTheDocument()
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

    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    fireEvent.click(screen.getByText('Submit Decisions & Next'))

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

    expect(mockFetch).toHaveBeenCalledWith('/api/politicians/claim', { method: 'POST' })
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
      fireEvent.click(screen.getByText('Submit Decisions & Next'))
      await waitFor(() => expect(replace).toHaveBeenCalledWith('/login'))
      expect(mockFetch).toHaveBeenCalledTimes(1)
    })

    it('leaves an open source for setup when a background refresh is refused', async () => {
      render(<PoliticianEvaluation politician={politician} />)
      fireEvent.click(screen.getAllByRole('button', { name: 'View source' })[0])
      mockFetch.mockResolvedValueOnce(Response.json({ code: 'review-paused' }, { status: 503 }))
      await notifySource(testSource)
      expect(replace).toHaveBeenCalledWith('/setup')
    })

    it('does not redirect for ordinary backend errors', async () => {
      mockFetch.mockResolvedValueOnce(
        Response.json(
          { message: 'Unavailable' },
          { status: 503, statusText: 'Service Unavailable' },
        ),
      )
      render(<PoliticianEvaluation politician={politician} />)
      fireEvent.click(screen.getByText('Skip Politician'))
      expect(await screen.findByRole('alert')).toHaveTextContent('Service Unavailable')
      expect(replace).not.toHaveBeenCalled()
    })

    it('goes to setup if the next claim is refused after a successful submission', async () => {
      mockFetch
        .mockResolvedValueOnce(Response.json({ success: true, errors: [], message: 'OK' }))
        .mockResolvedValueOnce(Response.json({ code: 'review-paused' }, { status: 403 }))
      render(<PoliticianEvaluation politician={politician} />)
      fireEvent.click(screen.getAllByText('✓ Accept')[0])
      fireEvent.click(screen.getByText('Submit Decisions & Next'))
      await waitFor(() => expect(replace).toHaveBeenCalledExactlyOnceWith('/setup'))
      expect(mockFetch).toHaveBeenCalledTimes(2)
      expect(mockRouterRefresh).not.toHaveBeenCalled()
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })
  })

  it('skips all undecided actions when skipping the politician', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(screen.getByText('Skip Politician'))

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
      expect(mockFetch).toHaveBeenCalledWith('/api/politicians/claim', { method: 'POST' })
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
      setLanguages: vi.fn(),
      setCountries: vi.fn(),
    })

    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit Decisions & Next'))

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/claim?languages=Q1860&languages=Q188&countries=Q30',
        { method: 'POST' },
      )
    })
  })

  it('submits the current action IDs when a second citation joins a decided proposal', async () => {
    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByRole('button', { name: '✓ Accept', description: /birthplace/ }))
    const citation = { ...politician.actions[0], id: 'new-citation' }
    mockFetch.mockResolvedValueOnce(
      Response.json({ ...politician, actions: [...politician.actions, citation] }),
    )
    await notifySource(testSource)
    fireEvent.click(screen.getByText('Submit Decisions & Next'))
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
    fireEvent.click(screen.getByText('Skip Politician'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Unavailable')
    fireEvent.click(await screen.findByRole('button', { name: 'Next Politician' }))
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
    mockFetch.mockImplementation((_url, options) => {
      if (options?.method === 'PATCH') {
        return mockApiResponse(result)
      }
      if (options?.method === 'POST') {
        return mockApiResponse({ wikidata_id: 'Q12345' })
      }
      return mockApiResponse(politician)
    })

    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit Decisions & Next'))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(result.errors[0])
    })
    expect(mockRouterPush).not.toHaveBeenCalled()
    expect(screen.queryByText('Submit Decisions & Next')).not.toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: 'Next Politician' }))
    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/api/politicians/claim', { method: 'POST' })
      expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345')
    })
  })

  it('keeps the review on a same-QID refresh and resets it on QID navigation', async () => {
    const loadPage = (data: Politician) => {
      vi.mocked(fetchWithAuth).mockResolvedValueOnce(Response.json(data))
      return PoliticianPage({ params: Promise.resolve({ qid: data.wikidata_id }) })
    }
    const { rerender, unmount } = render(await loadPage(politician))
    fireEvent.click(screen.getAllByRole('button', { name: '✓ Accept' })[0])

    rerender(await loadPage(politician))
    expect(screen.getByRole('button', { name: 'Submit Decisions & Next' })).toBeVisible()

    rerender(await loadPage({ ...politician, wikidata_id: 'Q111111' }))
    expect(screen.getByRole('button', { name: 'Skip Politician' })).toBeVisible()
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
    const skip = screen.getByRole('button', { name: 'Skip Politician' })
    expect(skip).not.toBeDisabled()
    fireEvent.click(skip)

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/api/politicians/Q987654',
        expect.objectContaining({ method: 'PATCH' }),
      )
    })
  })

  it('shows newly extracted actions after a source-status refresh', async () => {
    const processing: Politician = {
      ...politician,
      sources: [{ ...testSource, status: 'processing' }],
      actions: [],
    }
    mockUseFilters.mockReturnValue({ languageQids: ['Q1860', 'Q188'], countryQids: [] })
    render(<PoliticianEvaluation politician={processing} />)

    await notifySource(testSource, ['Q111111', processing.wikidata_id])
    expect(mockRouterRefresh).not.toHaveBeenCalled()
    expect(mockFetch.mock.calls[0][0]).toBe(
      '/api/politicians/Q987654?enrich=false&languages=Q1860&languages=Q188',
    )
    expect(screen.getByRole('heading', { name: 'Birthplace' })).toBeInTheDocument()
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Skip Politician' })).not.toBeDisabled()
    expect(
      screen.queryByText(
        'Source ingestion is in progress. Review items will appear automatically.',
      ),
    ).not.toBeInTheDocument()
    expect(mockFetch.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(0)
  })

  it('ignores a source-status event for other politicians even if the source is shared', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    await notifySource({ ...testSource, status: 'enrichment_error' }, ['Q111111'])

    expect(mockFetch).not.toHaveBeenCalled()
  })

  it.each<[SourceStatus, number | null, string]>([
    ['browser_error', null, 'Browser error'],
    ['internal_error', null, 'Internal error'],
    ['invalid_content', 200, 'No readable content'],
    ['fetch_error', 503, 'Could not load page (HTTP 503)'],
    ['fetch_error', 404, 'Could not load page (HTTP 404)'],
    ['fetch_error', null, 'Could not load page'],
  ])('labels %s with HTTP code %s on the failed source only', async (status, code, label) => {
    const failed = {
      ...testSource,
      id: 'failed',
      url: 'https://example.org/failed',
      status,
      http_status_code: code,
    }
    render(<PoliticianEvaluation politician={politician} />)
    mockFetch.mockResolvedValueOnce(Response.json({ ...politician, sources: [testSource, failed] }))
    await notifySource(failed)

    expect(screen.getByText(label)).toBeVisible()
    expect(screen.getByRole('button', { name: 'View', description: failed.url })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Skip Politician' })).toBeEnabled()
    fireEvent.click(screen.getAllByRole('button', { name: '✓ Accept' })[0])
    expect(screen.getByRole('button', { name: 'Submit Decisions & Next' })).toBeEnabled()
  })

  it('re-reads a new source without enrichment and lets the user open its archive after enrichment fails', async () => {
    const failed: SourceResponse = { ...testSource, status: 'enrichment_error' }
    const empty = { ...politician, sources: [], actions: [] }
    render(<PoliticianEvaluation politician={empty} />)
    mockFetch
      .mockResolvedValueOnce(Response.json({ ...failed, status: 'processing' }, { status: 202 }))
      .mockResolvedValueOnce(Response.json({ ...empty, sources: [failed] }))

    fireEvent.click(screen.getByRole('button', { name: '+ Add Source' }))
    fireEvent.change(screen.getByRole('textbox'), { target: { value: failed.url } })
    fireEvent.click(screen.getByRole('button', { name: '+ Add' }))

    expect(await screen.findByText('Enrichment failed')).toBeVisible()
    expect(mockFetch.mock.calls[1][0]).toBe('/api/politicians/Q987654?enrich=false')
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View' }))
    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${failed.id}/html`)
  })

  it('does not switch the open proposal when an added source finishes processing', async () => {
    const added = { ...testSource, id: 'new', url: 'https://example.org/' }
    const processing = { ...added, status: 'processing' }
    mockFetch
      .mockResolvedValueOnce(Response.json(processing, { status: 202 }))
      .mockResolvedValueOnce(Response.json({ ...politician, sources: [testSource, processing] }))
      .mockResolvedValueOnce(Response.json({ ...politician, sources: [testSource, added] }))
    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Source' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Source URL' }), {
      target: { value: added.url },
    })
    fireEvent.click(screen.getByRole('button', { name: '+ Add' }))
    await screen.findByText('Processing')
    const proposal = within(screen.getByRole('group', { name: /Proposed citizenship/ }))
    fireEvent.click(proposal.getByRole('button', { name: 'View source' }))
    const archive = screen.getByTitle('Source')
    await notifySource(added)
    expect(screen.queryByText('Processing')).not.toBeInTheDocument()
    expect(screen.getByTitle('Source')).toBe(archive)
    expect(screen.getByRole('mark')).toHaveTextContent('French politician')
  })

  it('updates highlights for the selected proposal when another source finishes ingesting', async () => {
    const otherSource: SourceResponse = {
      ...testSource,
      id: 'archived-2',
      url: 'https://example.org/',
    }
    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getByRole('button', { name: 'View' }))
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
    mockFetch.mockResolvedValueOnce(
      Response.json({
        ...politician,
        sources: [testSource, otherSource],
        actions: [...politician.actions, added],
      }),
    )

    await notifySource(otherSource)

    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${testSource.id}/html`)
    expect(screen.getAllByRole('mark').map((mark) => mark.textContent)).toEqual([
      '"French politician"',
      '"Citizen of France"',
    ])
  })
})

describe('PoliticianEvaluation - no next politician', () => {
  beforeEach(() => {
    mockFetch.mockImplementation((_url, options) => {
      if (options?.method === 'PATCH') {
        return mockApiResponse({ success: true, message: 'OK', errors: [] })
      }
      if (options?.method === 'POST') {
        return mockApiResponse({ wikidata_id: null })
      }
      return mockApiResponse(politician)
    })
  })

  it('returns home on submit when no next politician is available', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit Decisions & Next'))

    await waitFor(() => {
      expect(mockRouterPush).toHaveBeenCalledWith('/?empty=1')
    })
  })

  it('skips all pending actions when skipping with no next politician', async () => {
    render(<PoliticianEvaluation politician={politician} />)

    fireEvent.click(screen.getByText('Skip Politician'))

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
