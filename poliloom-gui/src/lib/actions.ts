import type {
  Action,
  ActionEvidence,
  ReviewSubmitPayload,
  Statement,
  StatementFact,
  SubmittedAction,
} from '@/types'
import { parseTimeValue, timeValue, type ParsedTime } from '@/lib/wikidata/dateParser'
import { compareTimes, parseTimeframe } from '@/lib/wikidata/qualifierParser'

// --- Review decision state ---

/** Explicit review decisions by proposal key. */
export type ProposalDecisions = Record<string, boolean>

/** Expand each proposal decision to the action IDs currently in the review. */
export function buildSubmission(
  actions: Action[],
  decisions: ProposalDecisions,
): ReviewSubmitPayload {
  const submitted: SubmittedAction[] = []
  const skips: string[] = []

  for (const action of actions) {
    const decision = decisions[action.group_key]
    if (decision === undefined) {
      skips.push(action.id)
      continue
    }
    submitted.push({ id: action.id, is_accepted: decision })
  }

  return { actions: submitted, skips }
}

// --- Review sections ---

const propertyTitles = new Map([
  ['P569', 'Birth date'],
  ['P570', 'Death date'],
  ['P39', 'Positions'],
  ['P19', 'Birthplace'],
  ['P27', 'Citizenship'],
])

export interface StatementSection {
  property: string
  title: string
  items: StatementItem[]
}

/** A cached statement with its proposals, or a standalone proposal. */
export interface StatementItem {
  statement: Statement | null
  proposals: Proposal[]
  /** Another term of a proposed position, not the target of an edit. */
  existingPosition?: Statement
}

function itemFact(item: StatementItem): StatementFact {
  return item.statement?.document ?? item.proposals[0].after
}

/** Shared passages count once; identical quotations at different locations do not. */
function proposalEvidence(actions: Action[]): ActionEvidence[] {
  const evidence = actions.flatMap((action) => action.evidence)
  const bySource = Map.groupBy(evidence, (entry) => entry.source.id)
  return Array.from(bySource.values(), (group) => {
    const passages = group.flatMap((entry) => entry.passages)
    const distinct = new Map(passages.map((passage) => [passage.id, passage]))
    return { source: group[0].source, passages: Array.from(distinct.values()) }
  }).sort((a, b) => a.source.url.localeCompare(b.source.url))
}

/** One review decision for equivalent actions, including all their citations. */
export type Proposal = Omit<Action, 'id'>

export function reviewProposals(actions: Action[]): Proposal[] {
  const groups = Map.groupBy(actions, (action) => action.group_key)
  return Array.from(groups.values(), (group) => ({
    ...group[0],
    references_to_add: group.flatMap((action) => action.references_to_add),
    evidence: proposalEvidence(group),
  }))
}

export interface SourceSelection {
  sourceId: string
  proposalKey: string | null
}

function buildItems(statements: Statement[], proposals: Proposal[]): StatementItem[] {
  const targets = new Map<string, StatementItem>(
    statements.map((statement) => [statement.document.id, { statement, proposals: [] }]),
  )
  const items = Array.from(targets.values())

  for (const proposal of proposals) {
    const id = proposal.target_wikidata_statement_id
    if (proposal.change !== 'add' && id === null) {
      throw new Error(
        `Proposal ${proposal.group_key} changes an existing statement but has no target`,
      )
    }
    const target = id && targets.get(id)
    if (target) {
      target.proposals.push(proposal)
      continue
    }

    const item: StatementItem = { statement: null, proposals: [proposal] }
    const { property, value } = proposal.after
    if (proposal.change === 'add' && property.id === 'P39' && value.type === 'value') {
      item.existingPosition = statements.find(
        ({ document }) => document.value.content === value.content,
      )
    }
    items.push(item)
  }
  return items
}

function parsedTimeOf(item: StatementItem): ParsedTime | null {
  const time = timeValue(itemFact(item).value)
  return time ? parseTimeValue(time) : null
}

function compareByStartDate(a: StatementItem, b: StatementItem): number {
  const startA = parseTimeframe(itemFact(a).qualifiers).start
  const startB = parseTimeframe(itemFact(b).qualifiers).start

  if (!startA && !startB) return 0
  if (!startA) return 1
  if (!startB) return -1

  return compareTimes(startA, startB)
}

function compareByDate(a: StatementItem, b: StatementItem): number {
  // Birth and death dates are alternatives, not a timeline. Show the current values first.
  if (a.statement && !b.statement) return -1
  if (!a.statement && b.statement) return 1
  const dateA = parsedTimeOf(a)
  const dateB = parsedTimeOf(b)

  if (!dateA && !dateB) return 0
  if (!dateA) return 1
  if (!dateB) return -1

  return dateB.precision - dateA.precision || compareTimes(dateA, dateB)
}

/** Show recorded statements and proposals together, omitting only empty sections. */
export function reviewSections(statements: Statement[], proposals: Proposal[]): StatementSection[] {
  const changes = Map.groupBy(proposals, (proposal) => proposal.after.property.id)
  const context = Map.groupBy(statements, (statement) => statement.document.property.id)
  const sections: StatementSection[] = []

  for (const property of changes.keys()) {
    if (!propertyTitles.has(property)) throw new Error(`Unexpected property ${property} in review`)
  }
  for (const [property, title] of propertyTitles) {
    if (!context.has(property) && !changes.has(property)) continue
    const items = buildItems(context.get(property) ?? [], changes.get(property) ?? [])
    if (property === 'P39') items.sort(compareByStartDate)
    if (property === 'P569' || property === 'P570') items.sort(compareByDate)
    sections.push({ property, title, items })
  }
  return sections
}
