import { render, screen, fireEvent, within } from '@testing-library/react'
import { beforeEach, vi } from 'vitest'
import { mockUseLabelLanguages } from '@/test/mocks'
import { StatementGroupView } from './StatementGroupView'
import type { StatementItem } from '@/lib/actions'
import type { ComponentProps } from 'react'
import type {
  Action,
  ActionEvidence,
  RestReference,
  RestSnak,
  RestValue,
  SourceResponse,
  Statement,
  StatementFact,
  TermMaps,
} from '@/types'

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

const cite = (url: string): RestReference => ({
  parts: [{ property: { id: 'P854' }, value: { type: 'value', content: url } }],
})

const mockSource: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test_Politician',
  url_hash: 'abc123',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const mockEvidence: ActionEvidence = {
  id: 'ev-1',
  source: mockSource,
  supporting_quotes: ['Test proof line'],
}

function fact(propertyId: string, value: RestValue, qualifiers: RestSnak[] = []): StatementFact {
  return { property: { id: propertyId }, value, qualifiers }
}

function statement(
  id: string,
  propertyId: string,
  value: RestValue,
  options: {
    qualifiers?: RestSnak[]
    references?: RestReference[]
    entityTerms?: TermMaps | null
  } = {},
): Statement {
  return {
    id,
    entity_terms: options.entityTerms ?? null,
    document: {
      id,
      rank: 'normal',
      property: { id: propertyId },
      value,
      qualifiers: options.qualifiers ?? [],
      references: options.references ?? [],
    },
  }
}

function addAction(
  id: string,
  propertyId: string,
  value: RestValue,
  options: {
    qualifiers?: RestSnak[]
    entityTerms?: TermMaps | null
    evidence?: ActionEvidence[]
    references?: RestReference[]
    groupKey?: string
  } = {},
): Action {
  return {
    id,
    target_wikidata_statement_id: null,
    before: null,
    after: fact(propertyId, value, options.qualifiers ?? []),
    references_to_add: options.references ?? [],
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

function referenceAction(
  id: string,
  statementId: string,
  before: StatementFact,
  references: RestReference[],
  options: { entityTerms?: TermMaps | null; evidence?: ActionEvidence[]; groupKey?: string } = {},
): Action {
  return {
    id,
    target_wikidata_statement_id: statementId,
    before,
    after: before,
    references_to_add: references,
    group_key: options.groupKey ?? id,
    change: 'reference',
    entity_terms: options.entityTerms ?? null,
    evidence: options.evidence ?? [],
  }
}

function renderGroup(
  items: StatementItem[],
  props: Partial<ComponentProps<typeof StatementGroupView>> = {},
) {
  const onDecision = vi.fn()
  render(
    <StatementGroupView
      group={{ key: 'group', items }}
      onDecision={onDecision}
      decisions={{}}
      {...props}
    />,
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
const secondEvidence = { id: 'ev-2', source: secondSource, supporting_quotes: ['Second proof'] }

describe('Wikidata context', () => {
  it('shows existing terms together without decisions or raw metadata', () => {
    renderGroup([
      {
        statement: statement('s2', 'P39', position, {
          qualifiers: [start, end],
          references: [cite(mockSource.url)],
        }),
        proposals: [],
      },
      { statement: term, proposals: [] },
    ])
    expect(screen.getAllByText('On Wikidata')).toHaveLength(2)
    expect(screen.getByText('January 1, 2020 – December 31, 2024')).toBeInTheDocument()
    expect(screen.getByText('Dates not recorded')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(screen.queryByText(/P580|P854/)).not.toBeInTheDocument()
  })

  it('shows a missing date once even with two proposed additions', () => {
    const alternatives = [birth, timeContent('+1991-00-00T00:00:00Z', 9)]
    renderGroup(
      alternatives.map((date, i) => ({
        statement: null,
        proposals: [[addAction(String(i), 'P569', date)]],
      })),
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
    const actions = [mockEvidence, secondEvidence].map((evidence) =>
      addAction(evidence.id, 'P39', position, {
        entityTerms: terms({ sv: 'Statsminister' }),
        qualifiers: [start],
        evidence: [evidence],
        groupKey: 'term',
      }),
    )
    const decide = renderGroup([{ statement: null, proposals: [actions] }], {
      activeSourceId: mockSource.id,
    })
    expect(screen.queryByText('On Wikidata')).not.toBeInTheDocument()
    const proposal = within(screen.getByRole('group', { name: /Proposed new position/ }))
    expect(proposal.getByRole('link', { name: 'Statsminister (Q400)' })).toBeInTheDocument()
    expect(proposal.getByText('Start date: January 1, 2020')).toBeInTheDocument()
    expect(proposal.getByRole('link', { name: mockSource.url })).toBeInTheDocument()
    expect(proposal.getByRole('link', { name: secondSource.url })).toBeInTheDocument()
    fireEvent.click(proposal.getByRole('button', { name: /Accept/ }))
    expect(decide).toHaveBeenCalledWith(actions, true)
  })

  it('highlights the evidence for the proposal reached by keyboard or pointer', () => {
    const onHover = vi.fn()
    const action = addAction('a1', 'P569', birth, { evidence: [mockEvidence] })
    renderGroup([{ statement: null, proposals: [[action]] }], {
      onHover,
      activeSourceId: mockSource.id,
    })
    fireEvent.focus(screen.getByRole('button', { name: /Accept/ }))
    expect(onHover).toHaveBeenCalledWith([mockEvidence])
    onHover.mockClear()
    fireEvent.mouseEnter(screen.getByRole('group', { name: /Proposed addition/ }))
    expect(onHover).toHaveBeenCalledWith([mockEvidence])
  })

  it('combines quotes from the same source and requires viewing it before deciding', () => {
    const onViewSource = vi.fn()
    const actions = [
      mockEvidence,
      { ...mockEvidence, id: 'ev-2', supporting_quotes: ['Test proof line', 'Second proof'] },
    ].map((evidence) =>
      addAction(evidence.id, 'P19', entityContent('Q300'), {
        entityTerms: terms({ sv: 'Teststad' }),
        evidence: [evidence],
        groupKey: 'place',
      }),
    )
    renderGroup([{ statement: null, proposals: [actions] }], { onViewSource })
    expect(screen.getByRole('heading', { name: 'Proposed birthplace' })).toBeInTheDocument()
    expect(screen.getByText('Teststad')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: mockSource.url })).toBeInTheDocument()
    expect(screen.getByText('"Test proof line"')).toBeInTheDocument()
    expect(screen.getByText('"Second proof"')).toBeInTheDocument()
    expect(screen.getByText('View source to decide')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Accept/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /View source/ }))
    expect(onViewSource).toHaveBeenCalledWith(mockSource, ['Test proof line', 'Second proof'])
  })

  it.each([true, false])(
    'keeps the decision visible without color when the source is inactive (%s)',
    (accepted) => {
      const action = addAction('a1', 'P27', entityContent('Q300'), { evidence: [mockEvidence] })
      renderGroup([{ statement: null, proposals: [[action]] }], { decisions: { a1: accepted } })
      expect(screen.getByText(accepted ? '✓ Accepted' : '× Discarded')).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Accept/ })).not.toBeInTheDocument()
    },
  )
})

describe('Proposed changes', () => {
  it('presents the current and more precise dates once each', () => {
    const year = timeContent('+1990-00-00T00:00:00Z', 9)
    const change = refineAction('a1', 's1', fact('P569', year), fact('P569', birth))
    renderGroup([{ statement: statement('s1', 'P569', year), proposals: [[change]] }])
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
    renderGroup([{ statement: city, proposals: [[change]] }])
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
    renderGroup([
      {
        statement: statement('s1', 'P39', position, { qualifiers: [old, end] }),
        proposals: [[change]],
      },
    ])
    expect(screen.getByText('2020')).toBeInTheDocument()
    expect(screen.getByText('December 31, 2024')).toBeInTheDocument()
    expect(
      screen.getByRole('group', { name: 'Proposed start date January 1, 2020' }),
    ).toBeInTheDocument()
  })

  it('keeps proposed start and end dates independently reviewable', () => {
    const proposals = [start, end].map((snak) => [
      refineAction(snak.property.id, 's1', term.document, fact('P39', position, [snak])),
    ])
    const decide = renderGroup([{ statement: term, proposals }])
    expect(screen.getAllByText('Not recorded')).toHaveLength(2)
    const first = screen.getByRole('group', { name: 'Proposed start date January 1, 2020' })
    const second = screen.getByRole('group', { name: 'Proposed end date December 31, 2024' })
    fireEvent.click(within(first).getByRole('button', { name: /Accept/ }))
    fireEvent.click(within(second).getByRole('button', { name: /Discard/ }))
    expect(decide).toHaveBeenCalledWith(proposals[0], true)
    expect(decide).toHaveBeenCalledWith(proposals[1], false)
  })

  it('does not present a missing target’s snapshot as current Wikidata', () => {
    const year = timeContent('+1990-00-00T00:00:00Z', 9)
    const change = refineAction('a1', 'gone', fact('P569', year), fact('P569', birth))
    renderGroup([{ statement: null, proposals: [[change]] }])
    expect(screen.queryByText('On Wikidata')).not.toBeInTheDocument()
    expect(screen.getByText('Based on: 1990')).toBeInTheDocument()
    expect(screen.getByText('May 15, 1990')).toBeInTheDocument()
  })

  it('distinguishes the original reference target from a different cached value', () => {
    const year = timeContent('+1990-00-00T00:00:00Z', 9)
    const reference = referenceAction('a1', 's1', fact('P569', year), [cite(mockSource.url)])
    renderGroup([{ statement: statement('s1', 'P569', birth), proposals: [[reference]] }])
    expect(screen.getByText('May 15, 1990')).toBeInTheDocument()
    expect(screen.getByText('Based on: 1990')).toBeInTheDocument()
  })

  it.each([1, 2])(
    'identifies a reference-only proposal with %i source(s) without repeating the value',
    (count) => {
      const actions = [mockEvidence, secondEvidence].slice(0, count).map((evidence) =>
        referenceAction(evidence.id, 's1', fact('P569', birth), [cite(evidence.source.url)], {
          evidence: [evidence],
          groupKey: 'reference',
        }),
      )
      renderGroup([{ statement: statement('s1', 'P569', birth), proposals: [actions] }], {
        activeSourceId: mockSource.id,
      })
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
