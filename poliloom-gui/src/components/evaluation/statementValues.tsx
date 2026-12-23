import type { ReactNode } from 'react'
import type { RestValue, Statement, StatementFact, TermMaps } from '@/types'
import type { Proposal } from '@/lib/actions'
import { parseTimeValue, timeValue } from '@/lib/wikidata/dateParser'
import { formatTimeframe, parseTimeframe } from '@/lib/wikidata/qualifierParser'
import { EntityLink } from './EntityLink'

function valueText(value: RestValue): string {
  const time = timeValue(value)
  if (time) return parseTimeValue(time).display
  if (value.type !== 'value') return value.type === 'somevalue' ? 'Unknown' : 'No value'
  return String(value.content)
}

export function valueDisplay(value: RestValue, terms: TermMaps | null): ReactNode {
  const text = valueText(value)
  if (!text.startsWith('Q')) return text
  return <EntityLink qid={text} terms={terms} />
}

export function positionDates(fact: StatementFact, detail: boolean) {
  const dates = parseTimeframe(fact.qualifiers)
  if (!detail) return formatTimeframe(dates)
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      <dt>Start date</dt>
      <dd>{dates.start?.display ?? 'Not recorded'}</dd>
      <dt>End date</dt>
      <dd>{dates.end?.display ?? 'Not recorded'}</dd>
    </dl>
  )
}

// A proposal can outlive the version of the statement it was prepared against.
export function snapshot(fact: StatementFact) {
  const value = valueText(fact.value)
  return fact.property.id === 'P39'
    ? `${value}, ${formatTimeframe(parseTimeframe(fact.qualifiers))}`
    : value
}

export function proposalDetails(proposal: Proposal, existingPosition: Statement | undefined) {
  const { change, before, after, entity_terms } = proposal
  if (change === 'reference') {
    const count = proposal.references_to_add.length
    return { label: count === 1 ? 'Proposed reference' : 'Proposed references', value: null }
  }

  const value = valueDisplay(after.value, entity_terms ?? existingPosition?.entity_terms ?? null)
  if (change === 'refine') {
    if (!before) throw new Error('Refinement has no before fact')
    if (after.property.id === 'P39') {
      const previous = parseTimeframe(before.qualifiers)
      const next = parseTimeframe(after.qualifiers)
      const startChanged = previous.start?.display !== next.start?.display
      const endChanged = previous.end?.display !== next.end?.display
      if (startChanged && !endChanged)
        return { label: 'Proposed start date', value: next.start?.display }
      if (endChanged && !startChanged)
        return { label: 'Proposed end date', value: next.end?.display }
      return { label: 'Proposed dates', value: positionDates(after, true) }
    }
    return { label: 'Proposed change', value }
  }

  switch (after.property.id) {
    case 'P39': {
      const dates = parseTimeframe(after.qualifiers)
      return {
        label: existingPosition ? 'Proposed additional term' : 'Proposed new position',
        value: (
          <>
            {value}
            {(dates.start || dates.end) && (
              <span className="block text-base font-medium">{formatTimeframe(dates)}</span>
            )}
          </>
        ),
      }
    }
    case 'P19':
      return { label: 'Proposed birthplace', value }
    case 'P27':
      return { label: 'Proposed citizenship', value }
    default:
      return { label: 'Proposed addition', value }
  }
}
