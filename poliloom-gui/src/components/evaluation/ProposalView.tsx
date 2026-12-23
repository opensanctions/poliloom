import { useId } from 'react'
import type { Proposal, StatementItem } from '@/lib/actions'
import { DecisionButtons } from './DecisionButtons'
import { SourceItem } from './SourceItem'
import { useSourceNavigation } from './SourceWorkspace'
import { proposalDetails, snapshot } from './statementValues'

interface ProposalViewProps {
  proposal: Proposal
  item: StatementItem
  describedBy: string
  decision: boolean | undefined
  onDecision: (accepted: boolean) => void
}

export function ProposalView({
  proposal,
  item,
  describedBy,
  decision,
  onDecision,
}: ProposalViewProps) {
  const headingId = useId()
  const { highlight } = useSourceNavigation()
  const { label, value } = proposalDetails(proposal, item.existingPosition)
  const target = item.statement?.document
  const basedOn = proposal.before && snapshot(proposal.before)
  const showSnapshot = basedOn && (!target || basedOn !== snapshot(target))

  return (
    <div
      role="group"
      aria-labelledby={headingId}
      className="space-y-3 sm:ps-7"
      onMouseEnter={() => highlight(proposal)}
      onFocus={() => highlight(proposal)}
    >
      <div id={headingId}>
        <h3 className="sm:-ms-7 flex items-start gap-2 text-sm font-semibold text-accent-foreground">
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
        {value && (
          <div className="mt-1 space-y-2 text-lg font-semibold text-foreground">{value}</div>
        )}
      </div>
      {proposal.evidence.length > 0 && (
        <div className="space-y-2">
          {proposal.evidence.map(({ source, passages }) => (
            <SourceItem
              key={source.id}
              page={source}
              citation={{ proposalKey: proposal.group_key, passages }}
            />
          ))}
        </div>
      )}
      <DecisionButtons
        decision={decision}
        onDecision={onDecision}
        describedBy={`${describedBy} ${headingId}`}
      />
    </div>
  )
}
