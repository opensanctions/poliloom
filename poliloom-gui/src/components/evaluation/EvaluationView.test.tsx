import {
  passage,
  terms,
  timeContent,
  entityContent,
  fact,
  statement,
  addAction,
  refineAction,
  referenceAction,
  startTimeQualifier,
} from '@/test/factories'
import { describe, it, expect, vi } from 'vitest'
import type { ComponentProps } from 'react'
import { reviewProposals } from '@/lib/actions'
import { screen, fireEvent, render, waitFor, within } from '@testing-library/react'
import { mockUseLabelLanguages } from '@/test/mocks'
import {
  EvaluationView,
  type ReviewData,
  useReview,
  findInitialSelection,
  findSelectionForSource,
} from './EvaluationView'
import type { Action, ActionEvidence, RestSnak, SourceResponse } from '@/types'

type WrapperProps = Pick<ComponentProps<typeof EvaluationView>, 'onSubmit' | 'onAddSource'> & {
  politician: ReviewData
}

function ControlledEvaluationView({ politician, ...props }: WrapperProps) {
  const review = useReview(politician, [])
  return (
    <EvaluationView
      {...props}
      header={null}
      review={review}
      footer={({ submit }) =>
        props.onSubmit && <button onClick={submit}>Submit Decisions &amp; Next</button>
      }
    />
  )
}

const endTimeQualifier = (time: string, precision = 11): RestSnak => ({
  property: { id: 'P582' },
  value: timeContent(time, precision),
})

function evidence(id: string, source: SourceResponse, quotation: string): ActionEvidence {
  return { source, passages: [passage(id, quotation)] }
}

const source1: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const source2: SourceResponse = {
  id: 'archived-2',
  url: 'https://gov.example.com/official',
  fetch_timestamp: '2024-02-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const source3: SourceResponse = {
  id: 'archived-3',
  url: 'https://news.example.com/bio',
  fetch_timestamp: '2024-03-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const politicianWithDifferentSources: ReviewData = {
  sources: [source1, source2, source3],
  statements: [],
  actions: [
    addAction('action-1', 'P569', timeContent('+1975-06-15T00:00:00Z'), {
      evidence: [evidence('ev-1', source1, 'born June 15')],
    }),
    addAction('action-2', 'P39', entityContent('Q200'), {
      evidence: [evidence('ev-2', source2, 'elected governor')],
      qualifiers: [startTimeQualifier('+2018-01-01T00:00:00Z')],
      entityTerms: terms({ en: 'Governor' }),
    }),
    addAction('action-3', 'P19', entityContent('Q300'), {
      evidence: [evidence('ev-3', source3, 'born in Capital City')],
      entityTerms: terms({ en: 'Capital City' }),
    }),
  ],
}

const birthStatement = statement('stmt-1', 'P569', timeContent('+1980-01-01T00:00:00Z'))

const positionStatement = statement('stmt-2', 'P39', entityContent('Q400'), {
  qualifiers: [startTimeQualifier('+2020-01-01T00:00:00Z')],
  entityTerms: terms({ en: 'Mayor', sv: 'Borgmästare' }),
})

const birthplaceStatement = statement('stmt-3', 'P19', entityContent('Q500'), {
  entityTerms: terms({ en: 'Test City' }),
})

const politicianWithStatements: ReviewData = {
  sources: [source1],
  statements: [birthStatement, positionStatement, birthplaceStatement],
  actions: [
    refineAction(
      'edit-1',
      'stmt-1',
      fact('P569', timeContent('+1980-01-01T00:00:00Z')),
      fact('P569', timeContent('+1980-01-02T00:00:00Z')),
      { evidence: [evidence('ev-e1', source1, 'born January 2')] },
    ),
  ],
}

describe('EvaluationView', () => {
  describe('source handling', () => {
    it('auto-loads the first action evidence source on mount', () => {
      render(<ControlledEvaluationView politician={politicianWithDifferentSources} />)

      const iframe = screen.getByTitle('Source')
      expect(iframe).toHaveAttribute('sandbox', 'allow-same-origin')
      expect(iframe).toHaveAttribute('src', `/api/sources/${source1.id}/html`)

      expect(screen.getByRole('button', { name: 'Viewing source' })).toHaveAccessibleDescription(
        source1.url,
      )
    })

    it('switches the source and highlights only its selected passage', () => {
      render(<ControlledEvaluationView politician={politicianWithDifferentSources} />)
      for (const [source, quote] of [
        [source2, 'elected governor'],
        [source3, 'born in Capital City'],
        [source1, 'born June 15'],
      ] as const) {
        fireEvent.click(
          screen.getByRole('button', { name: 'View source', description: source.url }),
        )
        expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${source.id}/html`)
        expect(screen.getByRole('button', { name: 'Viewing source' })).toHaveAccessibleDescription(
          source.url,
        )
        expect(screen.getByRole('mark')).toHaveTextContent(quote)
      }
    })

    it('opens a source directly without keeping proposal highlights', () => {
      render(<ControlledEvaluationView politician={politicianWithDifferentSources} />)
      expect(screen.getByRole('mark')).toHaveTextContent('born June 15')
      fireEvent.click(screen.getByRole('button', { name: 'Viewing' }))
      expect(screen.queryByRole('mark')).not.toBeInTheDocument()
      expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${source1.id}/html`)
    })

    it('shows no source section for statements without actions', () => {
      render(<ControlledEvaluationView politician={politicianWithStatements} />)

      // Only the edit action has evidence; statements render no View buttons of their own.
      const viewButtons = screen.getAllByRole('button', { name: /View(ing)? source/ })
      expect(viewButtons.length).toBe(1)
    })
  })

  describe('rendering statements and actions', () => {
    it('renders statements as current Wikidata context', () => {
      render(<ControlledEvaluationView politician={politicianWithStatements} />)

      expect(screen.getByRole('heading', { name: 'Positions' })).toBeInTheDocument()
      expect(screen.getByText(/Mayor/)).toBeInTheDocument()
      expect(screen.getByText('Start date: January 1, 2020')).toBeInTheDocument()
      expect(screen.getByText('Birth date')).toBeInTheDocument()
      expect(screen.getByText('January 1, 1980')).toBeInTheDocument()
    })

    it('renders create actions as proposals with accept and discard buttons', () => {
      render(<ControlledEvaluationView politician={politicianWithDifferentSources} />)

      expect(screen.getByText('June 15, 1975')).toBeInTheDocument()
      // The active source is source1, so only action-1's controls are live.
      expect(screen.getAllByRole('button', { name: /✓ Accept/ }).length).toBe(1)
      expect(screen.getAllByRole('button', { name: /× Discard/ }).length).toBe(1)
      expect(screen.getAllByText('View source to decide').length).toBe(2)
    })

    it('puts the entire new position inside the proposal', () => {
      render(<ControlledEvaluationView politician={politicianWithDifferentSources} />)

      const position = screen.getByRole('group', { name: /Proposed new position/ })
      expect(within(position).getByRole('link', { name: 'Governor (Q200)' })).toBeInTheDocument()
      expect(position).toHaveTextContent('Start date: January 1, 2018')
      expect(within(position).getByText('"elected governor"')).toBeInTheDocument()
      expect(screen.getByText('Not recorded')).toBeInTheDocument()
    })

    it('keeps new terms in chronological order and edits and references inside their target terms', () => {
      const position = entityContent('Q400')
      const first = statement('first', 'P39', position, {
        qualifiers: [
          startTimeQualifier('+2006-00-00T00:00:00Z', 9),
          endTimeQualifier('+2010-00-00T00:00:00Z', 9),
        ],
        entityTerms: terms({ en: 'Mayor' }),
      })
      const middle = statement('middle', 'P39', position, {
        qualifiers: [startTimeQualifier('+2014-00-00T00:00:00Z', 9)],
        entityTerms: terms({ en: 'Mayor' }),
      })
      const politician: ReviewData = {
        ...politicianWithStatements,
        statements: [positionStatement, middle, first],
        actions: [
          addAction('term', 'P39', position, {
            qualifiers: [
              startTimeQualifier('+2010-01-01T00:00:00Z'),
              endTimeQualifier('+2013-12-31T00:00:00Z'),
            ],
          }),
          refineAction(
            'end',
            'middle',
            middle.document,
            fact('P39', position, [
              ...middle.document.qualifiers,
              endTimeQualifier('+2018-12-31T00:00:00Z'),
            ]),
          ),
          referenceAction('cite', 'first', first.document, [
            { parts: [{ property: { id: 'P854' }, value: entityContent(source1.url) }] },
          ]),
        ],
      }
      render(<ControlledEvaluationView politician={politician} />)
      const rows = screen.getAllByRole('listitem')
      expect(rows).toHaveLength(4)
      expect(rows[0]).toHaveAccessibleName('On Wikidata Mayor (Q400) 2006 – 2010')
      expect(within(rows[0]).getByText('Proposed reference')).toBeInTheDocument()
      expect(within(rows[1]).queryByText('On Wikidata')).not.toBeInTheDocument()
      expect(
        within(rows[1]).getByRole('group', { name: /Proposed additional term/ }),
      ).toHaveTextContent('January 1, 2010 – December 31, 2013')
      expect(within(rows[1]).getByRole('button', { name: /Accept/ })).toHaveAccessibleDescription(
        /Proposed additional term Mayor/,
      )
      expect(rows[2]).toHaveAccessibleName(
        'On Wikidata Mayor (Q400) Start date 2014 End date Not recorded',
      )
      expect(within(rows[2]).getByRole('button', { name: /Accept/ })).toHaveAccessibleDescription(
        /Mayor.*2014.*Proposed end date December 31, 2018/,
      )
      expect(rows[3]).toHaveAccessibleName('On Wikidata Mayor (Q400) Start date: January 1, 2020')
      expect(within(rows[3]).queryByRole('button')).not.toBeInTheDocument()
    })

    it('renders position labels in the browser language', () => {
      mockUseLabelLanguages.mockReturnValue(['sv'])
      render(<ControlledEvaluationView politician={politicianWithStatements} />)

      expect(screen.getByText(/Borgmästare/)).toBeInTheDocument()
    })

    it('falls back to the QID when an entity has no labels', () => {
      const politician: ReviewData = {
        ...politicianWithStatements,
        statements: [statement('stmt-3', 'P19', entityContent('Q500'), { entityTerms: null })],
        actions: [],
      }

      render(<ControlledEvaluationView politician={politician} />)

      expect(screen.getByRole('link', { name: /Q500/ })).toBeInTheDocument()
    })

    it('renders edit actions next to their target statement using the patch', () => {
      render(<ControlledEvaluationView politician={politicianWithStatements} />)

      expect(
        screen.getByRole('group', { name: 'Proposed change January 2, 1980' }),
      ).toBeInTheDocument()
      expect(screen.getByText('"born January 2"')).toBeInTheDocument()
    })
  })

  describe('decisions', () => {
    function matchingProposals(kind: Action['change']) {
      const date = timeContent('+1975-06-15T00:00:00Z')
      const current = kind === 'refine' ? timeContent('+1975-00-00T00:00:00Z', 9) : date
      const target = statement('birth', 'P569', current)
      const proposal = (id: string, source: SourceResponse) => {
        const references = [
          { parts: [{ property: { id: 'P854' }, value: entityContent(source.url) }] },
        ]
        const sources = [evidence(`ev-${id}`, source, 'born June 15')]
        const groupKey = 'same-change'
        switch (kind) {
          case 'add':
            return addAction(id, 'P569', date, { evidence: sources, references, groupKey })
          case 'refine':
            return refineAction(id, target.document.id, fact('P569', current), fact('P569', date), {
              evidence: sources,
              groupKey,
            })
          case 'reference':
            return referenceAction(id, target.document.id, fact('P569', date), references, {
              evidence: sources,
              groupKey,
            })
        }
      }
      return {
        statements: kind === 'add' ? [] : [target],
        first: proposal('action-1', source1),
        second: proposal('action-2', source2),
        unrelated: addAction('action-3', 'P569', timeContent('+1980-06-15T00:00:00Z'), {
          evidence: [evidence('ev-3', source3, 'born in 1980')],
        }),
      }
    }

    it('hides decision buttons until the action source is viewed', () => {
      const politician: ReviewData = {
        ...politicianWithDifferentSources,
        actions: [
          addAction('action-1', 'P569', timeContent('+1975-06-15T00:00:00Z'), {
            evidence: [evidence('ev-1', source1, 'born June 15')],
          }),
          addAction('action-1b', 'P570', timeContent('+2005-05-05T00:00:00Z'), {
            evidence: [evidence('ev-1b', source1, 'died May 5')],
          }),
          addAction('action-3', 'P19', entityContent('Q300'), {
            evidence: [evidence('ev-3', source3, 'born in Capital City')],
          }),
        ],
      }

      render(<ControlledEvaluationView politician={politician} />)

      // Source 1 is active; the two source-1 actions are live, the source-3 one is not.
      expect(screen.getAllByText('View source to decide').length).toBe(1)
      expect(screen.getAllByRole('button', { name: /✓ Accept/ }).length).toBe(2)

      const viewButtons = screen.getAllByRole('button', { name: /View(ing)? source/ })
      fireEvent.click(viewButtons[2])

      expect(screen.getAllByText('View source to decide').length).toBe(2)
      expect(screen.getAllByRole('button', { name: /✓ Accept/ }).length).toBe(1)
    })

    it.each([
      { kind: 'add', accepted: true },
      { kind: 'refine', accepted: true },
      { kind: 'reference', accepted: false },
    ] as const)(
      'decides all shown members of a $kind proposal with one control',
      async ({ kind, accepted }) => {
        const onSubmit = vi.fn().mockResolvedValue(undefined)
        const { statements, first, second, unrelated } = matchingProposals(kind)
        render(
          <ControlledEvaluationView
            politician={{
              ...politicianWithDifferentSources,
              statements,
              actions: [first, second, unrelated],
            }}
            onSubmit={onSubmit}
          />,
        )

        expect(screen.getAllByText('View source to decide')).toHaveLength(1)
        const button = screen.getByRole('button', { name: accepted ? '✓ Accept' : '× Discard' })
        fireEvent.click(button)
        expect(button).toHaveAttribute('aria-pressed', 'true')
        fireEvent.click(button)
        expect(button).toHaveAttribute('aria-pressed', 'false')
        fireEvent.click(button)
        fireEvent.click(screen.getByRole('button', { name: /Submit Decisions & Next/ }))

        await waitFor(() =>
          expect(onSubmit).toHaveBeenCalledWith({
            actions: [
              { id: first.id, is_accepted: accepted },
              { id: second.id, is_accepted: accepted },
            ],
            skips: [unrelated.id],
          }),
        )
      },
    )

    it.each([
      { kind: 'add', accepted: true },
      { kind: 'refine', accepted: false },
      { kind: 'reference', accepted: true },
    ] as const)(
      'keeps the $kind row decision when an equivalent source arrives before Submit',
      async ({ kind, accepted }) => {
        const onSubmit = vi.fn().mockResolvedValue(undefined)
        const { statements, first, second, unrelated } = matchingProposals(kind)
        const view = (actions: Action[]) => (
          <ControlledEvaluationView
            politician={{ ...politicianWithDifferentSources, statements, actions }}
            onSubmit={onSubmit}
          />
        )
        const { rerender } = render(view([first, unrelated]))
        const decisionButton = { name: accepted ? '✓ Accept' : '× Discard' }
        fireEvent.click(screen.getByRole('button', decisionButton))

        rerender(view([second, first, unrelated]))
        expect(screen.getAllByText('"born June 15"')).toHaveLength(2)
        expect(
          screen.getByRole('button', {
            name: accepted ? '✓ Accepted' : '× Discarded',
            pressed: true,
          }),
        ).toBeInTheDocument()
        fireEvent.click(screen.getByRole('button', { name: /Submit Decisions & Next/ }))

        await waitFor(() =>
          expect(onSubmit).toHaveBeenCalledWith({
            actions: [
              { id: second.id, is_accepted: accepted },
              { id: first.id, is_accepted: accepted },
            ],
            skips: [unrelated.id],
          }),
        )
      },
    )

    it('submits decisions for decided actions and skips the undecided ones', async () => {
      const onSubmit = vi.fn().mockResolvedValue(undefined)
      render(
        <ControlledEvaluationView
          politician={politicianWithDifferentSources}
          onSubmit={onSubmit}
        />,
      )

      fireEvent.click(screen.getAllByRole('button', { name: /✓ Accept/ })[0])

      // Decide action-2 after viewing its source.
      fireEvent.click(screen.getAllByRole('button', { name: /View(ing)? source/ })[1])
      fireEvent.click(screen.getAllByRole('button', { name: /× Discard/ })[0])
      fireEvent.click(screen.getByRole('button', { name: /Submit Decisions & Next/ }))

      await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
      expect(onSubmit).toHaveBeenCalledWith({
        actions: [
          { id: 'action-1', is_accepted: true },
          { id: 'action-2', is_accepted: false },
        ],
        skips: ['action-3'],
      })
    })
  })

  it('keeps the URL and reports the error when adding a source fails', async () => {
    const onAddSource = vi.fn().mockRejectedValue(new Error('Source unavailable'))
    render(
      <ControlledEvaluationView
        politician={politicianWithDifferentSources}
        onAddSource={onAddSource}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: '+ Add Source' }))
    const input = screen.getByRole('textbox', { name: 'Source URL' })
    fireEvent.change(input, { target: { value: 'https://example.com' } })
    fireEvent.click(screen.getByRole('button', { name: '+ Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Source unavailable')
    expect(input).toHaveValue('https://example.com')
    expect(input).toBeInvalid()
  })
})

describe('source selection', () => {
  const english = { ...source1, language_qids: ['Q1860'] }
  const french = { ...source2, language_qids: ['Q150'] }
  const proposals = reviewProposals(politicianWithDifferentSources.actions)

  it('prefers ready evidence in a selected language, otherwise the first ready source', () => {
    const ready = reviewProposals([
      addAction('birth', 'P569', timeContent('+1990-01-01T00:00:00Z'), {
        evidence: [
          evidence('e1', { ...french, id: 'failed', status: 'enrichment_error' }, 'failed'),
          evidence('e2', { ...french, id: 'pending', status: 'processing' }, 'pending'),
          evidence('e3', english, 'en quote'),
        ],
      }),
      addAction('death', 'P570', timeContent('+2020-02-02T00:00:00Z'), {
        evidence: [evidence('e4', french, 'fr quote')],
      }),
    ])
    expect(findInitialSelection(ready, ['Q150'])).toEqual({
      sourceId: french.id,
      proposalKey: 'death',
    })
    expect(findInitialSelection(ready, ['Q188'])).toEqual({
      sourceId: english.id,
      proposalKey: 'birth',
    })
    expect(findInitialSelection(ready, [])?.sourceId).toBe(english.id)
    expect(findInitialSelection([], [])).toBeNull()
  })

  it('selects a completed source with its first proposal, or alone when uncited', () => {
    expect(findSelectionForSource([source2], proposals, source2.id)).toEqual({
      sourceId: source2.id,
      proposalKey: 'action-2',
    })
    expect(findSelectionForSource([source2], [], source2.id)).toEqual({
      sourceId: source2.id,
      proposalKey: null,
    })
  })

  it('ignores unknown, processing and failed sources', () => {
    expect(findSelectionForSource([], proposals, source1.id)).toBeNull()
    for (const status of ['processing', 'enrichment_error'] as const) {
      expect(findSelectionForSource([{ ...source1, status }], proposals, source1.id)).toBeNull()
    }
  })
})
