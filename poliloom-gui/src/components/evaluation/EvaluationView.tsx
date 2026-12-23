'use client'

import { useState, useMemo, type ReactNode } from 'react'
import type { Politician } from '@/types'
import { reviewProposals, reviewSections, type ProposalDecisions } from '@/lib/actions'
import { SourceWorkspace } from './SourceWorkspace'
import { StatementSectionView } from './StatementSectionView'
import { SourcesSection } from './SourcesSection'

export type ReviewData = Pick<Politician, 'sources' | 'statements' | 'actions'>

interface EvaluationViewProps {
  politician: ReviewData
  title: ReactNode
  footer: (decisions: ProposalDecisions) => ReactNode
  sourceUrl?: (id: string) => string
  onAddSource?: (url: string) => Promise<void>
}

export function EvaluationView({
  politician,
  title,
  footer,
  sourceUrl,
  onAddSource,
}: EvaluationViewProps) {
  const [decisions, setDecisions] = useState<ProposalDecisions>({})
  const sections = useMemo(
    () => reviewSections(politician.statements, reviewProposals(politician.actions)),
    [politician.statements, politician.actions],
  )
  const proposals = sections.flatMap(({ items }) => items.flatMap((item) => item.proposals))
  const sources = politician.sources.toSorted((a, b) => a.url.localeCompare(b.url))

  function handleDecision(key: string, isAccepted: boolean) {
    setDecisions((prev) => {
      const next = { ...prev }
      if (next[key] === isAccepted) {
        delete next[key]
      } else {
        next[key] = isAccepted
      }
      return next
    })
  }

  return (
    <SourceWorkspace proposals={proposals} sources={sources} sourceUrl={sourceUrl}>
      <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6 sm:space-y-8">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <SourcesSection sources={sources} onAddSource={onAddSource} />

        {sections.map((section) => (
          <StatementSectionView
            key={section.property}
            section={section}
            decisions={decisions}
            onDecision={handleDecision}
          />
        ))}
      </div>

      <footer className="p-3 sm:p-6 border-t border-border space-y-3 max-h-[45dvh] overflow-y-auto">
        {footer(decisions)}
      </footer>
    </SourceWorkspace>
  )
}
