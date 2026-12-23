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
import { act, screen, fireEvent, render, waitFor, within } from '@testing-library/react'
import { mockUseLabelLanguages } from '@/test/mocks'
import { EvaluationView, type ReviewData } from './EvaluationView'
import type { Action, ActionEvidence, RestSnak, SourceResponse } from '@/types'

function Review(props: Pick<ComponentProps<typeof EvaluationView>, 'politician' | 'onAddSource'>) {
  return <EvaluationView {...props} title="Jane Doe" footer={() => null} />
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
  describe('source navigation', () => {
    it('navigates to a hidden source pane and back without losing focus or decisions', async () => {
      render(<Review politician={politicianWithDifferentSources} />)
      const url = window.location.href
      const pane = screen.getByRole('region', { name: 'Source' })
      pane.checkVisibility = () => false
      const header = within(screen.getByRole('banner'))
      const initial = screen.getByTitle('Source')
      const position = within(screen.getByRole('group', { name: /Proposed addition/ }))
      const view = position.getByRole('button', { name: 'View passage' })
      fireEvent.click(position.getByRole('button', { name: '✓ Accept' }))
      act(() => view.focus())
      expect(screen.getByTitle('Source')).toBe(initial)
      expect(header.queryByRole('button', { name: /Back/ })).not.toBeInTheDocument()

      fireEvent.click(view)
      expect(window.location.href).toBe(url)
      const panel = within(pane)
      const back = header.getByRole('button', { name: /Back/ })
      expect(back).toHaveFocus()
      expect(header.getByText(source1.url)).toBeInTheDocument()
      const archive = panel.getByTitle('Source')
      expect(archive).toHaveAttribute('sandbox', 'allow-same-origin')
      expect(panel.queryByRole('button')).not.toBeInTheDocument()
      window.history.back()
      await waitFor(() => expect(view).toHaveFocus())
      expect(back).not.toBeInTheDocument()
      window.history.forward()
      const reopened = await header.findByRole('button', { name: /Back/ })
      expect(reopened).toHaveFocus()
      expect(screen.getByTitle('Source')).toBe(archive)
      fireEvent.click(reopened)
      await waitFor(() => expect(view).toHaveFocus())
      expect(screen.getByTitle('Source')).toBe(archive)
      expect(
        position.getByRole('button', { name: '✓ Accepted', pressed: true }),
      ).toBeInTheDocument()
    })
  })

  describe('source handling', () => {
    it('starts on the first citation in review order, not the order it arrived in', () => {
      const { actions, ...rest } = politicianWithDifferentSources
      const birth = {
        ...actions[0],
        evidence: [evidence('other', source3, 'another citation'), ...actions[0].evidence],
      }
      render(<Review politician={{ ...rest, actions: [actions[1], birth] }} />)

      expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${source1.id}/html`)
      expect(screen.getByRole('mark')).toHaveTextContent('born June 15')
    })

    it('opens the first completed source when there are no proposals', () => {
      const sources: SourceResponse[] = [source3, { ...source1, status: 'processing' }, source2]
      render(<Review politician={{ sources, statements: [], actions: [] }} />)

      expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${source2.id}/html`)
    })

    it('switches passages in a visible pane without adding history entries', () => {
      const push = vi.spyOn(window.history, 'pushState')
      render(<Review politician={politicianWithDifferentSources} />)
      for (const [source, quote] of [
        [source2, 'elected governor'],
        [source3, 'born in Capital City'],
        [source1, 'born June 15'],
      ] as const) {
        fireEvent.click(
          screen.getByRole('button', { name: 'View passage', description: source.url }),
        )
        expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${source.id}/html`)
        expect(
          screen.getByRole('button', { name: 'View passage', current: true }),
        ).toHaveAccessibleDescription(source.url)
        expect(screen.getByRole('mark')).toHaveTextContent(quote)
      }
      expect(push).not.toHaveBeenCalled()
      expect(screen.queryByRole('button', { name: /Back/ })).not.toBeInTheDocument()
    })

    it('opens a source directly without keeping proposal highlights', () => {
      render(<Review politician={politicianWithDifferentSources} />)
      fireEvent.click(
        screen.getByRole('button', { name: 'View passage', description: source1.url }),
      )
      expect(screen.getByRole('mark')).toHaveTextContent('born June 15')
      fireEvent.click(screen.getByRole('button', { name: 'View source', current: true }))
      expect(screen.queryByRole('mark')).not.toBeInTheDocument()
      expect(screen.getByTitle('Source')).toHaveAttribute('src', `/api/sources/${source1.id}/html`)
    })

    it('highlights the evidence reached by keyboard or pointer without opening the mobile viewer', () => {
      const politician = politicianWithDifferentSources
      const actions = politician.actions.slice(0, 2).map((action, i) => ({
        ...action,
        evidence: [evidence(`passage-${i}`, source1, `Quotation ${i}`)],
      }))
      render(<Review politician={{ ...politician, actions }} />)
      const [first, second] = screen.getAllByRole('group')
      fireEvent.focus(within(second).getByRole('button', { name: /Accept/ }))
      expect(
        within(second).getByRole('button', { name: 'View passage', current: true }),
      ).toBeVisible()
      expect(screen.getByRole('mark')).toHaveTextContent('Quotation 1')
      fireEvent.mouseEnter(first)
      expect(screen.getByRole('mark')).toHaveTextContent('Quotation 0')
      expect(screen.queryByRole('button', { name: /Back/ })).not.toBeInTheDocument()
    })

    it('offers the original link and archived source even without quotations', () => {
      const action = {
        ...politicianWithDifferentSources.actions[0],
        evidence: [{ source: source1, passages: [] }],
      }
      render(<Review politician={{ ...politicianWithDifferentSources, actions: [action] }} />)
      const proposal = within(screen.getByRole('group'))
      expect(proposal.getByRole('link', { name: source1.url })).toHaveAttribute('href', source1.url)
      expect(
        proposal.getByRole('button', { name: 'View source', description: source1.url }),
      ).toBeEnabled()
      expect(proposal.queryByRole('blockquote')).not.toBeInTheDocument()
    })

    it('shows no source section for statements without actions', () => {
      render(<Review politician={politicianWithStatements} />)

      // Only the edit action has evidence; statements render no View buttons of their own.
      const viewButtons = screen.getAllByRole('button', { name: 'View passage' })
      expect(viewButtons.length).toBe(1)
    })
  })

  describe('rendering statements and actions', () => {
    it('renders statements as current Wikidata context', () => {
      render(<Review politician={politicianWithStatements} />)

      expect(screen.getByRole('heading', { name: 'Positions' })).toBeInTheDocument()
      expect(screen.getByText(/Mayor/)).toBeInTheDocument()
      expect(screen.getByText('Start date: January 1, 2020')).toBeInTheDocument()
      expect(screen.getByText('Birth date')).toBeInTheDocument()
      expect(screen.getByText('January 1, 1980')).toBeInTheDocument()
    })

    it('puts the entire new position inside the proposal', () => {
      render(<Review politician={politicianWithDifferentSources} />)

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
      render(<Review politician={politician} />)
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
      render(<Review politician={politicianWithStatements} />)

      expect(screen.getByText(/Borgmästare/)).toBeInTheDocument()
    })

    it('falls back to the QID when an entity has no labels', () => {
      const politician: ReviewData = {
        ...politicianWithStatements,
        statements: [statement('stmt-3', 'P19', entityContent('Q500'), { entityTerms: null })],
        actions: [],
      }

      render(<Review politician={politician} />)

      expect(screen.getByRole('link', { name: /Q500/ })).toBeInTheDocument()
    })

    it('renders edit actions next to their target statement using the patch', () => {
      render(<Review politician={politicianWithStatements} />)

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
        first: proposal('action-1', source2),
        second: proposal('action-2', source1),
        unrelated: addAction('action-3', 'P569', timeContent('+1980-06-15T00:00:00Z'), {
          evidence: [evidence('ev-3', source3, 'born in 1980')],
        }),
      }
    }

    it.each([
      { kind: 'add', accepted: true },
      { kind: 'refine', accepted: true },
      { kind: 'reference', accepted: false },
    ] as const)(
      'keeps the open source and decision for a $kind proposal when equivalent evidence arrives',
      ({ kind, accepted }) => {
        const { statements, first, second, unrelated } = matchingProposals(kind)
        const view = (actions: Action[]) => (
          <Review politician={{ ...politicianWithDifferentSources, statements, actions }} />
        )
        const { rerender } = render(view([first, unrelated]))
        const archive = screen.getByTitle('Source')
        const button = screen.getByRole('button', {
          name: accepted ? '✓ Accept' : '× Discard',
          description: /June 15, 1975/,
        })
        fireEvent.click(button)
        rerender(view([second, first, unrelated]))
        expect(screen.getAllByText('"born June 15"')).toHaveLength(2)
        expect(screen.getByRole('button', { pressed: true })).toBe(button)
        fireEvent.click(button)
        expect(button).toHaveAttribute('aria-pressed', 'false')
        expect(screen.getByTitle('Source')).toBe(archive)
      },
    )
  })

  it('keeps the URL and reports the error when adding a source fails', async () => {
    const onAddSource = vi.fn().mockRejectedValue(new Error('Source unavailable'))
    render(<Review politician={politicianWithDifferentSources} onAddSource={onAddSource} />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add source' }))
    const input = screen.getByRole('textbox', { name: 'Source URL' })
    fireEvent.change(input, { target: { value: 'https://example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Source unavailable')
    expect(input).toHaveValue('https://example.com')
    expect(input).toBeInvalid()
  })
})
