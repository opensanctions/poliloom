import { useId, type ReactNode } from 'react'
import type { ProposalDecisions, StatementSection } from '@/lib/actions'
import { ProposalView } from './ProposalView'
import { positionDates, valueDisplay } from './statementValues'

interface StatementSectionProps {
  section: StatementSection
  decisions: ProposalDecisions
  onDecision: (key: string, accepted: boolean) => void
}

function CurrentValue({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <dl id={id} className="flex items-baseline justify-between gap-x-4 text-foreground-secondary">
      <dt className="order-last shrink-0 text-sm text-foreground-muted">On Wikidata</dt>
      <dd>{children}</dd>
    </dl>
  )
}

export function StatementSectionView({ section, decisions, onDecision }: StatementSectionProps) {
  const titleId = useId()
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
        {items.map((item) => {
          const { statement, proposals } = item
          const targetId = statement ? `${titleId}-${statement.document.id}` : undefined
          return (
            <li
              key={statement?.document.id ?? proposals[0].group_key}
              aria-labelledby={targetId}
              className="space-y-4 py-3 first:pt-0 last:pb-0"
            >
              {statement && (
                <CurrentValue id={targetId}>
                  {valueDisplay(statement.document.value, statement.entity_terms)}
                  {property === 'P39' && (
                    <div className="text-sm text-foreground-muted">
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
                  item={item}
                  describedBy={targetId ? `${titleId} ${targetId}` : titleId}
                  decision={decisions[proposal.group_key]}
                  onDecision={(accepted) => onDecision(proposal.group_key, accepted)}
                />
              ))}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
