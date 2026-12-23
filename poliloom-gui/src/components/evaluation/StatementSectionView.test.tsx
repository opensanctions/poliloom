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
} from '@/test/factories'
import { render, screen, fireEvent, within } from '@testing-library/react'
import { beforeEach, vi } from 'vitest'
import { mockUseLabelLanguages } from '@/test/mocks'
import { StatementSectionView } from './StatementSectionView'
import { reviewProposals, reviewSections, type ProposalDecisions } from '@/lib/actions'
import { SourceWorkspace } from './SourceWorkspace'
import type { Action, ActionEvidence, RestReference, SourceResponse, Statement } from '@/types'

const cite = (url: string): RestReference => ({
  parts: [{ property: { id: 'P854' }, value: { type: 'value', content: url } }],
})

const mockSource: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test_Politician',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const mockEvidence: ActionEvidence = {
  source: mockSource,
  passages: [passage('p0', 'Test proof line')],
}

function renderSection(
  statements: Statement[],
  actions: Action[],
  decisions: ProposalDecisions = {},
) {
  const onDecision = vi.fn()
  const proposals = reviewProposals(actions)
  render(
    <SourceWorkspace sources={[]} proposals={proposals}>
      <StatementSectionView
        section={reviewSections(statements, proposals)[0]}
        onDecision={onDecision}
        decisions={decisions}
      />
    </SourceWorkspace>,
  )
  return onDecision
}

beforeEach(() => {
  mockUseLabelLanguages.mockReturnValue(['sv'])
})

const birth = timeContent('+1990-05-15T00:00:00Z')
const start = { property: { id: 'P580' }, value: timeContent('+2020-01-01T00:00:00Z') }
const end = { property: { id: 'P582' }, value: timeContent('+2024-12-31T00:00:00Z') }
const position = entityContent('Q400')
const term = statement('s1', 'P39', position, { entityTerms: terms({ sv: 'Statsminister' }) })
const secondSource = { ...mockSource, id: 'archived-2', url: 'https://example.com/second' }
const secondEvidence = {
  source: secondSource,
  passages: [passage('p1', 'Second proof')],
}

describe('Wikidata context', () => {
  it('shows existing terms together without decisions or raw metadata', () => {
    renderSection(
      [
        statement('s2', 'P39', position, {
          qualifiers: [start, end],
          references: [cite(mockSource.url)],
        }),
        term,
      ],
      [addAction('new', 'P39', entityContent('Q500'))],
    )
    expect(screen.getAllByText('On Wikidata')).toHaveLength(2)
    expect(screen.getByText('January 1, 2020 – December 31, 2024')).toBeInTheDocument()
    expect(screen.getByText('Dates not recorded')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Accept/ })).toHaveLength(1)
    expect(screen.queryByText(/P580|P854/)).not.toBeInTheDocument()
  })

  it('expands all available entity terms inline, including languages without a label', () => {
    mockUseLabelLanguages.mockReturnValue(['en'])
    const city = statement('s1', 'P19', entityContent('Q727'), {
      entityTerms: {
        labels: { en: 'Amsterdam', ja: 'アムステルダム' },
        descriptions: { nl: 'hoofdstad van Nederland', en: 'capital of the Netherlands' },
        aliases: { nl: ['Mokum', 'A’dam'], 'zh-min-nan': ['Am-su-the-tam'] },
      },
    })
    renderSection([city], [])
    const toggle = screen.getByRole('button', { name: 'Languages for Amsterdam', expanded: false })
    expect(screen.getByText('capital of the Netherlands')).toBeVisible()
    expect(screen.queryByText('hoofdstad van Nederland')).not.toBeInTheDocument()
    expect(screen.queryByText('Mokum', { exact: false })).not.toBeInTheDocument()
    fireEvent.click(toggle)
    expect(screen.getByText('アムステルダム')).toBeVisible()
    expect(screen.getByText('Nederlands (Dutch)')).toBeVisible()
    expect(screen.getByText('hoofdstad van Nederland')).toBeVisible()
    expect(screen.getByText('Mokum, A’dam')).toBeVisible()
    expect(screen.getByText('zh-min-nan')).toBeVisible()
    expect(screen.getByText('Am-su-the-tam')).toBeVisible()
    fireEvent.click(toggle)
    expect(screen.queryByText('アムステルダム')).not.toBeInTheDocument()
    expect(screen.getByText('capital of the Netherlands')).toBeVisible()
  })

  it('shows a missing date once even with two proposed additions', () => {
    const alternatives = [birth, timeContent('+1991-00-00T00:00:00Z', 9)]
    renderSection(
      [],
      alternatives.map((date, i) => addAction(String(i), 'P569', date)),
    )
    expect(screen.getByText('Not recorded')).toBeInTheDocument()
    expect(screen.getAllByText('Proposed addition')).toHaveLength(2)
    expect(
      screen.getByRole('button', {
        name: /Accept/,
        description: 'Birth date Proposed addition May 15, 1990',
      }),
    ).toBeInTheDocument()
  })
})

describe('Proposed additions', () => {
  it('groups the new position and term with all supporting sources and one decision', () => {
    const actions = [mockEvidence, secondEvidence].map((evidence, index) =>
      addAction(`action-${index}`, 'P39', position, {
        entityTerms: terms({ sv: 'Statsminister' }),
        qualifiers: [start],
        evidence: [evidence],
        groupKey: 'term',
      }),
    )
    const decide = renderSection([], actions)
    expect(screen.queryByText('On Wikidata')).not.toBeInTheDocument()
    const proposal = within(screen.getByRole('group', { name: /Proposed new position/ }))
    expect(proposal.getByRole('link', { name: 'Statsminister (Q400)' })).toBeInTheDocument()
    expect(proposal.getByText('Start date: January 1, 2020')).toBeInTheDocument()
    expect(proposal.getByRole('link', { name: mockSource.url })).toBeInTheDocument()
    expect(proposal.getByRole('link', { name: secondSource.url })).toBeInTheDocument()
    fireEvent.click(proposal.getByRole('button', { name: /Accept/ }))
    expect(decide).toHaveBeenCalledWith('term', true)
  })

  it('combines shared passages once and preserves repeated text at distinct positions', () => {
    const actions = [
      mockEvidence,
      {
        ...mockEvidence,
        passages: [
          ...mockEvidence.passages,
          passage('repeat', 'Test proof line', 1),
          passage('other', 'Second proof', 2),
        ],
      },
    ].map((evidence, index) =>
      addAction(`action-${index}`, 'P19', entityContent('Q300'), {
        entityTerms: terms({ sv: 'Teststad' }),
        evidence: [evidence],
        groupKey: 'place',
      }),
    )
    renderSection([], actions)
    expect(screen.getByRole('heading', { name: 'Proposed birthplace' })).toBeInTheDocument()
    expect(screen.getByText('Teststad')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: mockSource.url })).toBeInTheDocument()
    expect(screen.getAllByText('"Test proof line"')).toHaveLength(2)
    expect(screen.getByText('"Second proof"')).toBeInTheDocument()
  })

  it.each([true, false])(
    'allows changing a decision without opening the source (accepted: %s)',
    (accepted) => {
      const action = addAction('a1', 'P27', entityContent('Q300'), { evidence: [mockEvidence] })
      const decide = renderSection([], [action], { a1: accepted })
      expect(
        screen.getByRole('button', {
          name: accepted ? '✓ Accepted' : '× Discarded',
          pressed: true,
        }),
      ).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: accepted ? '× Discard' : '✓ Accept' }))
      expect(decide).toHaveBeenCalledWith('a1', !accepted)
    },
  )
})

describe('Proposed changes', () => {
  it('presents the current and more precise dates once each', () => {
    const year = timeContent('+1990-00-00T00:00:00Z', 9)
    const change = refineAction('a1', 's1', fact('P569', year), fact('P569', birth))
    renderSection([statement('s1', 'P569', year)], [change])
    expect(screen.getByText('1990')).toBeInTheDocument()
    expect(screen.getByText('May 15, 1990')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Accept/ })).toHaveAccessibleDescription(
      'Birth date On Wikidata 1990 Proposed change May 15, 1990',
    )
  })

  it('uses the labels for the corresponding old and new entities', () => {
    const city = statement('s1', 'P19', entityContent('Q500'), {
      entityTerms: terms({ sv: 'Gamla staden' }),
    })
    const change = refineAction('a1', 's1', city.document, fact('P19', entityContent('Q900')), {
      entityTerms: terms({ sv: 'Nya staden' }),
    })
    renderSection([city], [change])
    expect(screen.getByRole('link', { name: 'Gamla staden (Q500)' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Nya staden (Q900)' })).toBeInTheDocument()
  })

  it('only proposes the changed part of a term', () => {
    const old = { ...start, value: timeContent('+2020-00-00T00:00:00Z', 9) }
    const change = refineAction(
      'a1',
      's1',
      fact('P39', position, [old, end]),
      fact('P39', position, [start, end]),
    )
    renderSection([statement('s1', 'P39', position, { qualifiers: [old, end] })], [change])
    expect(screen.getByText('2020')).toBeInTheDocument()
    expect(screen.getByText('December 31, 2024')).toBeInTheDocument()
    expect(
      screen.getByRole('group', { name: 'Proposed start date January 1, 2020' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Accept/ })).toHaveAccessibleDescription(
      'Positions On Wikidata Q400 Start date 2020 End date December 31, 2024 Proposed start date January 1, 2020',
    )
  })

  it('keeps proposed start and end dates independently reviewable', () => {
    const proposals = [start, end].map((snak) =>
      refineAction(snak.property.id, 's1', term.document, fact('P39', position, [snak])),
    )
    const decide = renderSection([term], proposals)
    expect(screen.getAllByText('Not recorded')).toHaveLength(2)
    const first = screen.getByRole('group', { name: 'Proposed start date January 1, 2020' })
    const second = screen.getByRole('group', { name: 'Proposed end date December 31, 2024' })
    fireEvent.click(within(first).getByRole('button', { name: /Accept/ }))
    fireEvent.click(within(second).getByRole('button', { name: /Discard/ }))
    expect(decide).toHaveBeenCalledWith('P580', true)
    expect(decide).toHaveBeenCalledWith('P582', false)
  })

  it('does not present a missing target’s snapshot as current Wikidata', () => {
    const year = timeContent('+1990-00-00T00:00:00Z', 9)
    const change = refineAction('a1', 'gone', fact('P569', year), fact('P569', birth))
    renderSection([], [change])
    expect(screen.queryByText('On Wikidata')).not.toBeInTheDocument()
    expect(screen.getByText('Based on: 1990')).toBeInTheDocument()
    expect(screen.getByText('May 15, 1990')).toBeInTheDocument()
  })

  it('distinguishes the original reference target from a different cached value', () => {
    const year = timeContent('+1990-00-00T00:00:00Z', 9)
    const reference = referenceAction('a1', 's1', fact('P569', year), [cite(mockSource.url)])
    renderSection([statement('s1', 'P569', birth)], [reference])
    expect(screen.getByText('May 15, 1990')).toBeInTheDocument()
    expect(screen.getByText('Based on: 1990')).toBeInTheDocument()
  })

  it.each([1, 2])(
    'identifies a reference-only proposal with %i source(s) without repeating the value',
    (count) => {
      const actions = [mockEvidence, secondEvidence].slice(0, count).map((evidence, index) =>
        referenceAction(`action-${index}`, 's1', fact('P569', birth), [cite(evidence.source.url)], {
          evidence: [evidence],
          groupKey: 'reference',
        }),
      )
      renderSection([statement('s1', 'P569', birth)], actions)
      expect(screen.getByText('May 15, 1990')).toBeInTheDocument()
      const proposal = within(
        screen.getByRole('group', {
          name: count === 1 ? 'Proposed reference' : 'Proposed references',
        }),
      )
      expect(proposal.getAllByRole('link')).toHaveLength(count)
      expect(proposal.getByRole('button', { name: /Accept/ })).toBeInTheDocument()
    },
  )
})
