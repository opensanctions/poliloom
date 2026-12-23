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
      <h2 id={titleId}>{title}</h2>
      {missingDate && <CurrentValue>Not recorded</CurrentValue>}
      <ul role="list" className="divide-y divide-border">
        {items.map((item) => {
          const { statement, proposals } = item
          const position = property === 'P39' ? statement : null
          const targetId = statement ? `${titleId}-${statement.document.id}` : undefined
          const contextIds = position ? `${targetId} ${targetId}-dates` : targetId
          return (
            <li
              key={statement?.document.id ?? proposals[0].group_key}
              aria-labelledby={contextIds}
              className="space-y-2 py-3 first:pt-0 last:pb-0"
            >
              {statement && (
                <CurrentValue id={targetId}>
                  {valueDisplay(statement.document.value, statement.entity_terms)}
                </CurrentValue>
              )}
              {(position || proposals.length > 0) && (
                <div
                  className={
                    statement ? 'space-y-4 border-s border-border ps-3 sm:ps-4' : undefined
                  }
                >
                  {position && (
                    <div id={`${targetId}-dates`} className="text-sm text-foreground-muted">
                      {positionDates(
                        position.document,
                        proposals.some((proposal) => proposal.change === 'refine'),
                      )}
                    </div>
                  )}
                  {proposals.map((proposal) => (
                    <ProposalView
                      key={proposal.group_key}
                      proposal={proposal}
                      item={item}
                      describedBy={contextIds ? `${titleId} ${contextIds}` : titleId}
                      decision={decisions[proposal.group_key]}
                      onDecision={(accepted) => onDecision(proposal.group_key, accepted)}
                    />
                  ))}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
