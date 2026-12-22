import { useId, type ReactNode } from 'react'
import type { Passage, RestValue, Statement, StatementFact, TermMaps } from '@/types'
import type { Proposal, ProposalDecisions, SourceSelection, StatementSection } from '@/lib/actions'
import { best_label } from '@/lib/labels'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { parseTimeValue, timeValue } from '@/lib/wikidata/dateParser'
import { formatTimeframe, parseTimeframe } from '@/lib/wikidata/qualifierParser'
import { Button } from '@/components/ui/Button'
import { EntityLink } from '@/components/ui/EntityLink'
import { StatementSource } from './StatementSource'

function valueText(value: RestValue): string {
  const time = timeValue(value)
  if (time) return parseTimeValue(time).display
  if (value.type !== 'value') return value.type === 'somevalue' ? 'Unknown' : 'No value'
  return String(value.content)
}

function valueDisplay(value: RestValue, terms: TermMaps | null, languages: string[]): ReactNode {
  const text = valueText(value)
  if (!text.startsWith('Q')) return text
  return <EntityLink entityId={text} entityName={best_label(terms, languages, text)} />
}

function positionDates(fact: StatementFact, detail: boolean) {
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
function snapshot(fact: StatementFact) {
  const value = valueText(fact.value)
  return fact.property.id === 'P39'
    ? `${value}, ${formatTimeframe(parseTimeframe(fact.qualifiers))}`
    : value
}

function proposalDetails(
  proposal: Proposal,
  existingPosition: Statement | undefined,
  languages: string[],
) {
  const { change, before, after, entity_terms } = proposal
  if (change === 'reference') {
    const count = proposal.references_to_add.length
    return { label: count === 1 ? 'Proposed reference' : 'Proposed references', value: null }
  }

  const value = valueDisplay(
    after.value,
    entity_terms ?? existingPosition?.entity_terms ?? null,
    languages,
  )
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

interface ReviewControls {
  decisions: ProposalDecisions
  onDecision: (key: string, isAccepted: boolean) => void
  onViewSource?: (selection: SourceSelection) => void
  activeSourceId?: string | null
  highlighted?: Passage[]
}

interface ProposalViewProps extends ReviewControls {
  proposal: Proposal
  titleId: string
  existingPosition?: Statement
  targetId?: string
  target?: StatementFact
}

function ProposalView({
  proposal,
  titleId,
  existingPosition,
  targetId,
  target,
  decisions,
  onDecision,
  onViewSource,
  activeSourceId,
  highlighted,
}: ProposalViewProps) {
  const headingId = useId()
  const languages = useLabelLanguages()
  const { label, value } = proposalDetails(proposal, existingPosition, languages)
  const { before, evidence, group_key } = proposal
  const basedOn = before && snapshot(before)
  const showSnapshot = basedOn && (!target || basedOn !== snapshot(target))
  const decision = decisions[group_key] ?? null
  const active = evidence.find(({ source }) => source.id === activeSourceId)
  const canDecide = evidence.length === 0 || active !== undefined
  const viewSource = (sourceId: string) => onViewSource?.({ sourceId, proposalKey: group_key })
  const highlight = () => {
    if (active) viewSource(active.source.id)
  }
  const description = [titleId, targetId, headingId].filter(Boolean).join(' ')

  return (
    <div
      role="group"
      aria-labelledby={headingId}
      className={`space-y-3 ps-7 ${target ? 'ms-5' : ''}`}
      onMouseEnter={highlight}
      onFocus={highlight}
    >
      <div id={headingId}>
        <h3 className="-ms-7 flex items-start gap-2 text-sm font-semibold text-accent-foreground dark:text-accent-foreground-hover">
          <svg
            aria-hidden="true"
            className="size-5 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="m4 16 13-13a2.83 2.83 0 0 1 4 4L8 20l-5 1zM15 5l4 4" />
          </svg>
          {label}
        </h3>
        {showSnapshot && <p className="text-sm text-foreground-secondary">Based on: {basedOn}</p>}
        {value && <div className="mt-1 text-lg font-semibold text-foreground">{value}</div>}
      </div>
      <StatementSource
        evidence={evidence}
        activeSourceId={activeSourceId}
        highlighted={highlighted}
        onViewSource={viewSource}
      />
      <div className="flex flex-wrap items-center justify-end gap-2 text-sm">
        {canDecide ? (
          <>
            <Button
              size="small"
              variant="success"
              active={decision === true}
              aria-pressed={decision === true}
              aria-describedby={description}
              onClick={() => onDecision(group_key, true)}
              title="Approve this change for submission to Wikidata"
            >
              {decision === true ? '✓ Accepted' : '✓ Accept'}
            </Button>
            <Button
              size="small"
              variant="danger"
              active={decision === false}
              aria-pressed={decision === false}
              aria-describedby={description}
              onClick={() => onDecision(group_key, false)}
              title="On submission, remove this proposal from review for everyone"
            >
              {decision === false ? '× Discarded' : '× Discard'}
            </Button>
          </>
        ) : decision === null ? (
          <span className="text-foreground-tertiary">View source to decide</span>
        ) : (
          <span
            className={`font-medium ${decision ? 'text-success-foreground' : 'text-danger-foreground'}`}
          >
            {decision ? '✓ Accepted' : '× Discarded'}
          </span>
        )}
      </div>
    </div>
  )
}

function CurrentValue({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <dl id={id} className="flex items-baseline justify-between gap-x-4 text-foreground-secondary">
      <dt className="order-last shrink-0 text-sm text-foreground-tertiary">On Wikidata</dt>
      <dd>{children}</dd>
    </dl>
  )
}

export function StatementSectionView({
  section,
  ...controls
}: { section: StatementSection } & ReviewControls) {
  const titleId = useId()
  const languages = useLabelLanguages()
  const { property, title, items } = section
  const missingDate =
    (property === 'P569' || property === 'P570') &&
    items.every(({ statement, proposals }) => !statement && proposals[0].change === 'add')

  return (
    <section aria-labelledby={titleId} className="space-y-4 wrap-anywhere">
      <h2 id={titleId} className="text-xl font-semibold text-foreground">
        {title}
      </h2>
      {missingDate && <CurrentValue>Not recorded</CurrentValue>}
      <ul role="list" className="divide-y divide-border">
        {items.map(({ statement, proposals, existingPosition }) => {
          const targetId = statement ? `${titleId}-${statement.document.id}` : undefined
          return (
            <li
              key={statement?.document.id ?? proposals[0].group_key}
              aria-labelledby={targetId}
              className="space-y-4 py-3 first:pt-0 last:pb-0"
            >
              {statement && (
                <CurrentValue id={targetId}>
                  {valueDisplay(statement.document.value, statement.entity_terms, languages)}
                  {property === 'P39' && (
                    <div className="text-sm text-foreground-tertiary">
                      {positionDates(
                        statement.document,
                        proposals.some((proposal) => proposal.change === 'refine'),
                      )}
                    </div>
                  )}
                </CurrentValue>
              )}
              {proposals.map((proposal) => (
                <ProposalView
                  key={proposal.group_key}
                  proposal={proposal}
                  titleId={titleId}
                  existingPosition={existingPosition}
                  targetId={targetId}
                  target={statement?.document}
                  {...controls}
                />
              ))}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
