import { describe, it, expect } from 'vitest'
import { buildSubmission, reviewProposals, reviewSections } from './actions'
import type {
  Action,
  RestReference,
  RestSnak,
  RestStatement,
  RestValue,
  SourceResponse,
  Statement,
  StatementFact,
} from '@/types'

// --- Fixtures ---

const mockSource: SourceResponse = {
  id: 'src-1',
  url: 'https://example.com',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const timeContent = (time: string, precision: number): RestValue => ({
  type: 'value',
  content: { time, precision, calendarmodel: 'http://www.wikidata.org/entity/Q1985727' },
})

const entityContent = (qid: string): RestValue => ({ type: 'value', content: qid })

const startTimeQualifier = (time: string, precision = 11): RestSnak => ({
  property: { id: 'P580' },
  value: timeContent(time, precision),
})

function fact(propertyId: string, value: RestValue, qualifiers: RestSnak[] = []): StatementFact {
  return { property: { id: propertyId }, value, qualifiers }
}

function statement(
  id: string,
  propertyId: string,
  value: RestValue,
  options: {
    documentId?: string
    qualifiers?: RestSnak[]
    references?: RestReference[]
  } = {},
): Statement {
  const document: RestStatement = {
    id: options.documentId ?? id,
    rank: 'normal',
    property: { id: propertyId },
    value,
    qualifiers: options.qualifiers ?? [],
    references: options.references ?? [],
  }
  return { id, document, entity_terms: null }
}

function action(
  id: string,
  options: {
    change?: Action['change']
    target?: string | null
    before?: StatementFact | null
    after?: StatementFact
    groupKey?: string
    referencesToAdd?: RestReference[]
  } = {},
): Action {
  return {
    id,
    target_wikidata_statement_id: options.target ?? null,
    before: options.before ?? null,
    after: options.after ?? fact('P569', timeContent('+2000-01-01T00:00:00Z', 11)),
    references_to_add: options.referencesToAdd ?? [],
    group_key: options.groupKey ?? id,
    change: options.change ?? 'add',
    entity_terms: null,
    evidence: [{ source: mockSource, passages: [] }],
  }
}

function addAction(
  id: string,
  propertyId: string,
  value: RestValue,
  qualifiers: RestSnak[] = [],
  groupKey = id,
): Action {
  return action(id, {
    change: 'add',
    after: fact(propertyId, value, qualifiers),
    groupKey,
  })
}

function editAction(
  id: string,
  target: string,
  before: StatementFact,
  after: StatementFact,
  groupKey = id,
): Action {
  return action(id, { change: 'refine', target, before, after, groupKey })
}

// --- Decision state ---

describe('buildSubmission', () => {
  it('emits decided actions as id/decision pairs', () => {
    const first = action('a1', { groupKey: 'g1' })
    const second = action('a2', { groupKey: 'g1' })
    const edited = action('a3', {
      groupKey: 'g2',
      change: 'refine',
      target: 's1',
      before: fact('P569', entityContent('Q1')),
    })

    const payload = buildSubmission([first, second, edited], { g1: true, g2: false })

    expect(payload).toEqual({
      actions: [
        { id: 'a1', is_accepted: true },
        { id: 'a2', is_accepted: true },
        { id: 'a3', is_accepted: false },
      ],
      skips: [],
    })
  })

  it('skips actions that have no explicit review decision', () => {
    expect(buildSubmission([action('a1'), action('a2')], {})).toEqual({
      actions: [],
      skips: ['a1', 'a2'],
    })
  })

  it('skips only still-undecided actions', () => {
    const actions = [action('a1'), action('a2')]

    const payload = buildSubmission(actions, { a1: true })

    expect(payload.actions.map((entry) => entry.id)).toEqual(['a1'])
    expect(payload.skips).toEqual(['a2'])
  })

  it('ignores a decision for a row no longer present', () => {
    expect(buildSubmission([], { a1: true })).toEqual({ actions: [], skips: [] })
  })
})

// --- Statement grouping ---

const birthDate = statement('row-1', 'P569', timeContent('+1990-05-15T00:00:00Z', 11), {
  documentId: 'Q1$birth',
})
const deathDate = statement('row-2', 'P570', timeContent('+2020-01-01T00:00:00Z', 11))
const governor2018 = statement('row-3', 'P39', entityContent('Q200'), {
  qualifiers: [startTimeQualifier('+2018-01-01T00:00:00Z')],
})
const governor2022 = statement('row-3b', 'P39', entityContent('Q200'), {
  qualifiers: [startTimeQualifier('+2022-01-01T00:00:00Z')],
})
const mayor2020 = statement('row-4', 'P39', entityContent('Q100'), {
  qualifiers: [startTimeQualifier('+2020-01-01T00:00:00Z')],
})
const birthplace = statement('row-5', 'P19', entityContent('Q300'))
const citizenship = statement('row-6', 'P27', entityContent('Q400'))

describe('reviewSections', () => {
  it('shows all recorded and proposed properties in review order', () => {
    const sections = reviewSections(
      [birthDate, governor2018, birthplace, citizenship],
      [
        action('death', { after: deathDate.document }),
        action('position', { after: mayor2020.document }),
        action('birth'),
      ],
    )
    expect(sections.map((section) => section.title)).toEqual([
      'Birth date',
      'Death date',
      'Positions',
      'Birthplace',
      'Citizenship',
    ])
    expect(sections[0].items.map((item) => item.statement)).toEqual([birthDate, null])
    expect(sections[1].items.map((item) => item.statement)).toEqual([null])
  })

  it('shows all recorded properties in the usual order when there are no proposals', () => {
    const sections = reviewSections([mayor2020, deathDate, birthDate], [])
    expect(sections.map((section) => section.title)).toEqual([
      'Birth date',
      'Death date',
      'Positions',
    ])
  })

  it('sorts existing dates by precision then value, with unknown dates last', () => {
    const vague = statement('s7', 'P569', timeContent('+1990-00-00T00:00:00Z', 9))
    const unknown = statement('s8', 'P569', { type: 'somevalue' })
    const [section] = reviewSections([unknown, vague, birthDate], [action('new')])
    expect(section.items.map((item) => item.statement)).toEqual([birthDate, vague, unknown, null])
  })

  it('keeps the existing birth date before a more precise proposed addition', () => {
    const year = statement('s7', 'P569', timeContent('+1990-00-00T00:00:00Z', 9))
    const addition = addAction('a1', 'P569', timeContent('+1990-05-15T00:00:00Z', 11))
    const sections = reviewSections([year], [addition])
    expect(sections[0].items[0].statement).toBe(year)
  })

  it('interleaves all positions and proposals by start date, regardless of item, with undated terms last', () => {
    const timeless = statement('s9', 'P39', entityContent('Q200'))
    const overlapping = addAction(
      'new',
      'P39',
      entityContent('Q500'),
      mayor2020.document.qualifiers,
    )
    const [section] = reviewSections(
      [timeless, governor2022, mayor2020, governor2018],
      [overlapping],
    )
    expect(section.items.map((item) => item.statement)).toEqual([
      governor2018,
      mayor2020,
      null,
      governor2022,
      timeless,
    ])
    expect(section.items[2].proposals).toMatchObject([{ group_key: overlapping.group_key }])
  })

  it('attaches edit actions to the cached statement matched by document id', () => {
    const valueRefinement = editAction(
      'a1',
      'Q1$birth',
      fact('P569', timeContent('+1990-05-15T00:00:00Z', 11)),
      fact('P569', timeContent('+1990-05-16T00:00:00Z', 11)),
    )
    const sections = reviewSections([birthDate, mayor2020], [valueRefinement])

    const dates = sections[0].items[0]
    expect(dates.statement).toBe(birthDate)
    expect(dates.proposals).toMatchObject([{ group_key: valueRefinement.group_key }])
  })

  it('combines additions by server group key, not by matching values', () => {
    const first = addAction('a1', 'P39', entityContent('Q500'), [], 'g1')
    const second = addAction('a2', 'P39', entityContent('Q500'), [], 'g1')
    const differentGroup = addAction('a3', 'P39', entityContent('Q500'), [], 'g2')

    const sections = reviewSections([], reviewProposals([first, second, differentGroup]))

    expect(sections[0].items).toMatchObject([
      { statement: null, proposals: [{ group_key: 'g1' }] },
      { statement: null, proposals: [{ group_key: 'g2' }] },
    ])
  })

  it('sorts create actions together with statements by timeframe', () => {
    const created = addAction('a1', 'P39', entityContent('Q200'), [
      startTimeQualifier('+2000-01-01T00:00:00Z'),
    ])
    const sections = reviewSections([governor2018], [created])

    expect(sections[0].items.map((i) => i.statement?.id ?? i.proposals[0].group_key)).toEqual([
      'a1',
      'row-3',
    ])
  })

  it('keeps a stable target when its cached statement is missing', () => {
    const orphan = editAction(
      'a1',
      'Q1$gone',
      fact('P569', timeContent('+1990-05-15T00:00:00Z', 11)),
      fact('P569', timeContent('+1990-05-16T00:00:00Z', 11)),
    )
    const sections = reviewSections([], [orphan])

    expect(orphan.target_wikidata_statement_id).toBe('Q1$gone')
    expect(sections[0].items).toMatchObject([
      { statement: null, proposals: [{ target_wikidata_statement_id: 'Q1$gone' }] },
    ])
  })

  it('does not silently hide unsupported proposals', () => {
    expect(() => reviewSections([], [addAction('a1', 'P106', entityContent('Q82955'))])).toThrow(
      /P106/,
    )
  })

  it('sorts a reference-only proposal by its cached statement context', () => {
    const reference = action('a1', {
      change: 'reference',
      target: 'Q1$birth',
      before: fact('P569', timeContent('+1990-05-15T00:00:00Z', 11)),
      after: fact('P569', timeContent('+1990-05-15T00:00:00Z', 11)),
      referencesToAdd: [
        { parts: [{ property: { id: 'P854' }, value: entityContent('https://x') }] },
      ],
    })
    const sections = reviewSections([birthDate], [reference])

    expect(sections[0].items[0].statement).toBe(birthDate)
    expect(sections[0].items[0].proposals).toMatchObject([{ group_key: reference.group_key }])
  })
})
