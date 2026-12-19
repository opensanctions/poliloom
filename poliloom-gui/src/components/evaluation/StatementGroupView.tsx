import { useId, type ReactNode } from 'react'
import type {
  Action,
  ActionEvidence,
  RestValue,
  SourceResponse,
  Statement,
  StatementFact,
  TermMaps,
} from '@/types'
import {
  itemFact,
  proposalEvidence,
  statementItemKey,
  type ProposalDecisions,
  type StatementGroup,
} from '@/lib/actions'
import { best_label } from '@/lib/labels'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { parseTimeValue, timeValue } from '@/lib/wikidata/dateParser'
import { formatTimeframe, parseTimeframe } from '@/lib/wikidata/qualifierParser'
import { Box } from '@/components/ui/Box'
import { Button } from '@/components/ui/Button'
import { EntityLink } from '@/components/ui/EntityLink'
import { HeaderedBox } from '@/components/ui/HeaderedBox'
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

function proposalDetails(proposal: Action[], hasTitle: boolean, languages: string[]) {
  const { change, before, after, entity_terms } = proposal[0]
  if (change === 'reference') {
    const count = proposal.reduce((sum, action) => sum + action.references_to_add.length, 0)
    return { label: count === 1 ? 'Proposed reference' : 'Proposed references', value: null }
  }

  const value = valueDisplay(after.value, entity_terms, languages)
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
      if (hasTitle) return { label: 'Proposed additional term', value: formatTimeframe(dates) }
      return {
        label: 'Proposed new position',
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
  onDecision: (proposal: Action[], isAccepted: boolean) => void
  onViewSource?: (source: SourceResponse, quotes?: string[]) => void
  onHover?: (evidence: ActionEvidence[]) => void
  activeSourceId?: string | null
}

interface ProposalViewProps extends ReviewControls {
  proposal: Action[]
  titleId?: string
  targetId?: string
  target?: StatementFact
}

function ProposalView({
  proposal,
  titleId,
  targetId,
  target,
  decisions,
  onDecision,
  onViewSource,
  onHover,
  activeSourceId,
}: ProposalViewProps) {
  const headingId = useId()
  const languages = useLabelLanguages()
  const { label, value } = proposalDetails(proposal, !!titleId, languages)
  const { before } = proposal[0]
  const basedOn = before && snapshot(before)
  const showSnapshot = basedOn && (!target || basedOn !== snapshot(target))
  const evidence = proposalEvidence(proposal)
  const decision = decisions[proposal[0].group_key] ?? null
  const canDecide =
    evidence.length === 0 || evidence.some(({ source }) => source.id === activeSourceId)
  const Heading = titleId ? 'h4' : 'h3'
  const description = [titleId, targetId, headingId].filter(Boolean).join(' ')

  return (
    <div
      role="group"
      aria-labelledby={headingId}
      className={`space-y-3 rounded-e-md border-s-4 border-accent-foreground bg-surface-muted p-4 ${target ? 'ms-5' : ''}`}
      onMouseEnter={() => onHover?.(evidence)}
      onFocus={() => onHover?.(evidence)}
    >
      <div id={headingId}>
        <Heading className="text-sm font-semibold text-foreground-secondary">{label}</Heading>
        {showSnapshot && <p className="text-sm text-foreground-secondary">Based on: {basedOn}</p>}
        {value && <div className="mt-1 text-lg font-semibold text-foreground">{value}</div>}
      </div>
      <StatementSource
        evidence={evidence}
        activeSourceId={activeSourceId}
        onViewSource={onViewSource}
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
              onClick={() => onDecision(proposal, true)}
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
              onClick={() => onDecision(proposal, false)}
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
    <dl id={id} className="flex flex-wrap items-baseline gap-x-5 gap-y-1 text-foreground-secondary">
      <dt className="text-sm font-medium text-foreground-tertiary">On Wikidata</dt>
      <dd>{children}</dd>
    </dl>
  )
}

function groupTitle(property: string, current: Statement | null | undefined, languages: string[]) {
  switch (property) {
    case 'P569':
      return 'Birth date'
    case 'P570':
      return 'Death date'
    case 'P19':
      return current && 'Birthplace'
    case 'P27':
      return current && 'Citizenship'
    case 'P39':
      return current && valueDisplay(current.document.value, current.entity_terms, languages)
  }
}

export function StatementGroupView({
  group,
  ...controls
}: { group: StatementGroup } & ReviewControls) {
  const titleId = useId()
  const languages = useLabelLanguages()
  const property = itemFact(group.items[0]).property.id
  const isDate = property === 'P569' || property === 'P570'
  const current = group.items.find((item) => item.statement)?.statement
  const title = groupTitle(property, current, languages)
  const missingDate =
    isDate && !current && group.items.every((item) => item.proposals[0][0].change === 'add')
  const rows = (
    <ul role="list" className="divide-y divide-border wrap-anywhere">
      {group.items.map((item) => {
        const { statement, proposals } = item
        const targetId = statement ? `${titleId}-${statement.document.id}` : undefined
        return (
          <li
            key={statementItemKey(item)}
            aria-labelledby={targetId}
            className="space-y-3 py-4 first:pt-0 last:pb-0"
          >
            {statement && (
              <CurrentValue id={targetId}>
                {property === 'P39'
                  ? positionDates(
                      statement.document,
                      proposals.some(([action]) => action.change === 'refine'),
                    )
                  : valueDisplay(statement.document.value, statement.entity_terms, languages)}
              </CurrentValue>
            )}
            {proposals.map((proposal) => (
              <ProposalView
                key={proposal[0].group_key}
                proposal={proposal}
                titleId={title ? titleId : undefined}
                targetId={targetId}
                target={statement?.document}
                {...controls}
              />
            ))}
          </li>
        )
      })}
    </ul>
  )
  if (!title) return <Box className="px-6 py-5">{rows}</Box>
  return (
    <HeaderedBox
      title={
        <span id={titleId} className="wrap-anywhere">
          {title}
        </span>
      }
    >
      {missingDate && (
        <div className="mb-4">
          <CurrentValue>Not recorded</CurrentValue>
        </div>
      )}
      {rows}
    </HeaderedBox>
  )
}
