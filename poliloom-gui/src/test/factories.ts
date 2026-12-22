import type {
  Action,
  ActionEvidence,
  RestReference,
  RestSnak,
  RestValue,
  Statement,
  StatementFact,
  CountryResponse,
  LanguageResponse,
  Passage,
  TermLabels,
  TermMaps,
} from '@/types'

// Typed factories for backend-mirrored response types. Each returns a
// complete, schema-exact object; tests override only the fields they
// exercise, so a fixture that diverges from the mirrored contract fails
// to compile.

export const terms = (labels: Record<string, string>): TermMaps => ({
  labels,
  descriptions: {},
  aliases: {},
})

/** Term map of the list endpoints, which ship labels only. */
export const labelTerms = (labels: Record<string, string>): TermLabels => ({ labels })

export function language(overrides: Partial<LanguageResponse> = {}): LanguageResponse {
  return {
    wikidata_id: 'Q1860',
    terms: labelTerms({ en: 'English' }),
    wikimedia_code: 'en',
    iso_639_1: 'en',
    iso_639_3: 'eng',
    sources_count: 0,
    ...overrides,
  }
}

export function country(overrides: Partial<CountryResponse> = {}): CountryResponse {
  return {
    wikidata_id: 'Q30',
    terms: labelTerms({ en: 'United States' }),
    citizenships_count: 0,
    ...overrides,
  }
}

export function passage(id: string, quotation: string, node = 0): Passage {
  return {
    id,
    quotation,
    start_node: node,
    start_offset: 0,
    end_node: node,
    end_offset: quotation.length,
  }
}

export const timeContent = (time: string, precision = 11): RestValue => ({
  type: 'value',
  content: { time, precision, calendarmodel: 'http://www.wikidata.org/entity/Q1985727' },
})

export const entityContent = (qid: string): RestValue => ({ type: 'value', content: qid })

export const startTimeQualifier = (time: string, precision = 11): RestSnak => ({
  property: { id: 'P580' },
  value: timeContent(time, precision),
})

export function fact(
  propertyId: string,
  value: RestValue,
  qualifiers: RestSnak[] = [],
): StatementFact {
  return { property: { id: propertyId }, value, qualifiers }
}

export function statement(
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
      ...fact(propertyId, value, options.qualifiers),
      references: options.references ?? [],
    },
  }
}

interface ActionOptions {
  entityTerms?: TermMaps | null
  evidence?: ActionEvidence[]
  groupKey?: string
}

export function addAction(
  id: string,
  propertyId: string,
  value: RestValue,
  options: ActionOptions & { qualifiers?: RestSnak[]; references?: RestReference[] } = {},
): Action {
  return {
    id,
    target_wikidata_statement_id: null,
    before: null,
    after: fact(propertyId, value, options.qualifiers),
    references_to_add: options.references ?? [],
    group_key: options.groupKey ?? id,
    change: 'add',
    entity_terms: options.entityTerms ?? null,
    evidence: options.evidence ?? [],
  }
}

export function refineAction(
  id: string,
  statementId: string,
  before: StatementFact,
  after: StatementFact,
  options: ActionOptions = {},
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

export function referenceAction(
  id: string,
  statementId: string,
  before: StatementFact,
  references: RestReference[],
  options: ActionOptions = {},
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
