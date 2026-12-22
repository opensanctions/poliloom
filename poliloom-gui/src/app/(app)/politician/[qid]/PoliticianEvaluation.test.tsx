import { passage } from '@/test/factories'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, fireEvent, waitFor, render, within, act } from '@testing-library/react'
import { useSession } from 'next-auth/react'
import '@/test/mocks'
import { mockRouterPush, mockRouterRefresh, mockFetch, mockUseFilters } from '@/test/mocks'
import { fetchWithAuth } from '@/lib/api-auth'
import { PoliticianEvaluation } from './PoliticianEvaluation'
import PoliticianPage from './page'
import type {
  Action,
  ActionEvidence,
  Politician,
  RestSnak,
  RestStatement,
  RestValue,
  SourceResponse,
  SourceStatus,
  SourceStatusEvent,
  Statement,
  StatementFact,
  TermMaps,
} from '@/types'

vi.mock('@/lib/api-auth', () => ({ fetchWithAuth: vi.fn() }))
vi.mock('@/lib/filters', () => ({ resolveLanguageQids: async () => [] }))

const mockUseEventStream = vi.fn()
vi.mock('@/contexts/EventStreamContext', () => ({
  useEventStream: (...args: unknown[]) => mockUseEventStream(...args),
}))

// --- Fixtures ---

const terms = (labels: Record<string, string>): TermMaps => ({
  labels,
  descriptions: {},
  aliases: {},
})

const timeContent = (time: string, precision = 11): RestValue => ({
  type: 'value',
  content: { time, precision, calendarmodel: 'http://www.wikidata.org/entity/Q1985727' },
})

const entityContent = (qid: string): RestValue => ({ type: 'value', content: qid })

const startTimeQualifier = (time: string): RestSnak => ({
  property: { id: 'P580' },
  value: timeContent(time),
})

const testSource: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const testEvidence: ActionEvidence = {
  source: testSource,
  passages: [passage('p0', 'born on January 1, 1970')],
}

function fact(propertyId: string, value: RestValue, qualifiers: RestSnak[] = []): StatementFact {
  return { property: { id: propertyId }, value, qualifiers }
}

function createAction(
  id: string,
  propertyId: string,
  value: RestValue,
  options: {
    qualifiers?: RestSnak[]
    entityTerms?: TermMaps | null
    evidence?: ActionEvidence[]
    groupKey?: string
  } = {},
): Action {
  return {
    id,
    target_wikidata_statement_id: null,
    before: null,
    after: fact(propertyId, value, options.qualifiers ?? []),
    references_to_add: [],
    group_key: options.groupKey ?? id,
    change: 'add',
    entity_terms: options.entityTerms ?? null,
    evidence: options.evidence ?? [],
  }
}

function refineAction(
  id: string,
  statementId: string,
  before: StatementFact,
  after: StatementFact,
  options: { entityTerms?: TermMaps | null; evidence?: ActionEvidence[]; groupKey?: string } = {},
): Action {
  return {
    id,
    target_wikidata_statement_id: statementId,
    before,
    after,
    references_to_add: [],
    group_key: options.groupKey ?? id,
    change: 'refine',
    entity_terms: options.entityTerms ?? null,
    evidence: options.evidence ?? [],
  }
}

function makeStatement(
  id: string,
  propertyId: string,
  value: RestValue,
  options: { qualifiers?: RestSnak[]; entityTerms?: TermMaps | null } = {},
): Statement {
  const document: RestStatement = {
    id,
    rank: 'normal',
    property: { id: propertyId },
    value,
    qualifiers: options.qualifiers ?? [],
    references: [],
  }
  return { id, document, entity_terms: options.entityTerms ?? null }
}

const politician: Politician = {
  wikidata_id: 'Q987654',
  terms: terms({ en: 'Test Politician' }),
  sources: [testSource],
  statements: [
    makeStatement('stmt-1', 'P569', timeContent('+1970-01-01T00:00:00Z')),
    makeStatement('stmt-2', 'P39', entityContent('Q555'), {
      qualifiers: [startTimeQualifier('+2020-01-01T00:00:00Z')],
      entityTerms: terms({ en: 'Mayor of Test City' }),
    }),
  ],
  actions: [
    createAction('action-1', 'P19', entityContent('Q123'), {
      entityTerms: terms({ en: 'Test City' }),
      evidence: [{ source: testSource, passages: [passage('p1', 'was born in Test City')] }],
    }),
    createAction('action-2', 'P27', entityContent('Q142'), {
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
    mockFetch.mockImplementation((url, options) => {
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

    expect(screen.getByText('Birthplace')).toBeInTheDocument()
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

  it('pauses an open review when permissions change and keeps the choices in this tab', async () => {
    const eligible = vi.mocked(useSession)()
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(
      within(screen.getByRole('group', { name: /Proposed birthplace/ })).getByText('✓ Accept'),
    )
    vi.mocked(useSession).mockReturnValue({
      status: 'authenticated',
      update: eligible.update,
      data: {
        expires: '',
        wikidata: { status: 'linked', edit: true, skipCaptcha: false, blocked: false },
      },
    })
    rerender(<PoliticianEvaluation politician={politician} />)
    expect(screen.getByRole('heading', { name: /additional verification/i })).toBeVisible()
    expect(screen.getByRole('alert')).toHaveTextContent(/only in this tab/)
    expect(
      screen.queryByRole('button', { name: 'Submit Decisions & Next' }),
    ).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    expect(eligible.update).toHaveBeenCalledWith({ recheckWikidata: true })
    vi.mocked(useSession).mockReturnValue(eligible)
    rerender(<PoliticianEvaluation politician={politician} />)
    expect(mockFetch).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Submit Decisions & Next' }))
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(JSON.parse(mockFetch.mock.calls[0][1]!.body as string).actions).toEqual([
      { id: 'action-1', is_accepted: true },
    ])
  })

  it('preserves a draft when the proxy refuses submission, without automatically resubmitting', async () => {
    const eligible = vi.mocked(useSession)()
    mockFetch.mockResolvedValueOnce(Response.json({ code: 'review-paused' }, { status: 503 }))
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit Decisions & Next'))
    expect(await screen.findByRole('heading', { name: /verification unavailable/i })).toBeVisible()
    expect(eligible.update).toHaveBeenCalledExactlyOnceWith()
    expect(mockRouterRefresh).not.toHaveBeenCalled()
    expect(mockRouterPush).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
    vi.mocked(useSession).mockReturnValue({
      status: 'authenticated',
      data: { ...eligible.data!, expires: 'new' },
      update: eligible.update,
    })
    rerender(<PoliticianEvaluation politician={politician} />)
    expect(screen.getByRole('alert')).toHaveTextContent(/not submitted/)
    expect(screen.getByRole('button', { name: 'Submit Decisions & Next' })).toBeEnabled()
    expect(mockFetch).toHaveBeenCalledTimes(1)
  })

  it('goes to setup if the next claim is refused after a successful submission', async () => {
    mockFetch
      .mockResolvedValueOnce(Response.json({ success: true, errors: [], message: 'OK' }))
      .mockResolvedValueOnce(Response.json({ code: 'review-paused' }, { status: 403 }))
    render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    fireEvent.click(screen.getByText('Submit Decisions & Next'))
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledExactlyOnceWith('/setup'))
    expect(mockFetch).toHaveBeenCalledTimes(2)
    expect(mockRouterRefresh).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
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

  it('shows decision errors and waits for an explicit next', async () => {
    const result = {
      success: false,
      message: 'Recorded 0 decisions or skips',
      errors: ['Action action-1 is not pending'],
    }
    mockFetch.mockImplementation((url, options) => {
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

    fireEvent.click(screen.getByRole('button', { name: 'Next Politician' }))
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

  it('keeps unsent decisions if permission loss is discovered by a background source refresh', async () => {
    const eligible = vi.mocked(useSession)()
    const { rerender } = render(<PoliticianEvaluation politician={politician} />)
    fireEvent.click(screen.getAllByText('✓ Accept')[0])
    mockFetch.mockResolvedValueOnce(Response.json({ code: 'review-paused' }, { status: 403 }))
    await notifySource(testSource)
    expect(eligible.update).toHaveBeenCalledExactlyOnceWith()
    expect(mockRouterRefresh).not.toHaveBeenCalled()
    expect(screen.getByRole('alert')).toHaveTextContent(/only in this tab/)
    vi.mocked(useSession).mockReturnValue({
      status: 'authenticated',
      data: { ...eligible.data!, expires: 'new' },
      update: eligible.update,
    })
    rerender(<PoliticianEvaluation politician={politician} />)
    expect(screen.getByRole('button', { name: 'Submit Decisions & Next' })).toBeEnabled()
    expect(mockFetch).toHaveBeenCalledTimes(1)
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
    expect(mockFetch).toHaveBeenCalledWith(
      '/api/politicians/Q987654?enrich=false&languages=Q1860&languages=Q188',
    )
    expect(screen.getByText('Birthplace')).toBeInTheDocument()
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
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('clears the processing notice after success without hiding the older failure label', async () => {
    const failed: SourceResponse = { ...testSource, id: 'failed', status: 'enrichment_error' }
    const processing: Politician = {
      ...politician,
      sources: [{ ...testSource, status: 'processing' }],
      actions: [],
    }
    render(<PoliticianEvaluation politician={processing} />)

    mockFetch.mockResolvedValueOnce(
      Response.json({ ...processing, sources: [failed, ...processing.sources] }),
    )
    await notifySource(failed)
    expect(screen.getByRole('status')).toHaveTextContent(/couldn't finish processing/)
    expect(screen.getByText('Select a Source')).toBeInTheDocument()

    mockFetch.mockResolvedValueOnce(Response.json({ ...politician, sources: [failed, testSource] }))
    await notifySource(testSource)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(screen.getByText('Enrichment failed')).toBeVisible()
    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${testSource.id}/html`)
  })

  it.each<[SourceStatus, number | null, string, boolean]>([
    ['browser_error', null, 'Browser error', true],
    ['internal_error', null, 'Internal error', true],
    ['invalid_content', null, 'No readable content', false],
    ['invalid_content', 200, 'No readable content', false],
    ['fetch_error', 408, 'Could not load page (HTTP 408)', true],
    ['fetch_error', 429, 'Could not load page (HTTP 429)', true],
    ['fetch_error', 503, 'Could not load page (HTTP 503)', true],
    ['fetch_error', 404, 'Could not load page (HTTP 404)', false],
    ['fetch_error', null, 'Could not load page', false],
  ])(
    'labels %s with HTTP code %s and only flags processing interruptions',
    async (status, code, label, interrupted) => {
      const failed = { ...testSource, id: 'failed', status, http_status_code: code }
      render(<PoliticianEvaluation politician={politician} />)
      mockFetch.mockResolvedValueOnce(
        Response.json({ ...politician, sources: [testSource, failed] }),
      )
      await notifySource(failed)

      expect(screen.getByText(label)).toBeVisible()
      expect(screen.getByRole('button', { name: 'View' })).toBeDisabled()
      expect(screen.getByRole('status')).toHaveTextContent(
        interrupted ? /couldn't finish processing/ : /^$/,
      )
      expect(screen.getByRole('button', { name: 'Skip Politician' })).toBeEnabled()
      fireEvent.click(screen.getAllByRole('button', { name: '✓ Accept' })[0])
      expect(screen.getByRole('button', { name: 'Submit Decisions & Next' })).toBeEnabled()
    },
  )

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
    expect(mockFetch).toHaveBeenNthCalledWith(2, '/api/politicians/Q987654?enrich=false')
    expect(screen.getByRole('status')).toHaveTextContent(/couldn't finish processing/)
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View' }))
    expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${failed.id}/html`)
  })

  it('updates highlights for the selected proposal when another source finishes ingesting', async () => {
    const otherSource: SourceResponse = {
      ...testSource,
      id: 'archived-2',
      url: 'https://example.org/',
    }
    render(<PoliticianEvaluation politician={politician} />)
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
    mockFetch.mockImplementation((url, options) => {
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
