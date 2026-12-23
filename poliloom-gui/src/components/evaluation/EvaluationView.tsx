'use client'

import { useEffect, useRef, useState, useMemo, type ReactNode } from 'react'
import type { Politician } from '@/types'
import {
  reviewProposals,
  reviewSections,
  type SourceSelection,
  type ProposalDecisions,
} from '@/lib/actions'
import { Page } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { StatementSectionView } from './StatementSectionView'
import { SourceViewer } from './SourceViewer'
import { SourcesSection } from './SourcesSection'

export type ReviewData = Pick<Politician, 'sources' | 'statements' | 'actions'>

interface EvaluationViewProps {
  politician: ReviewData
  header: ReactNode
  footer: (decisions: ProposalDecisions) => ReactNode
  sourceUrl?: (id: string) => string
  onAddSource?: (url: string) => Promise<void>
}

export function EvaluationView({
  politician,
  header,
  footer,
  sourceUrl = (id) => `/api/sources/${id}/html`,
  onAddSource,
}: EvaluationViewProps) {
  const [decisions, setDecisions] = useState<ProposalDecisions>({})
  const [selection, setSelection] = useState<SourceSelection | null>(null)
  const proposals = useMemo(() => reviewProposals(politician.actions), [politician.actions])
  const sections = useMemo(
    () => reviewSections(politician.statements, proposals),
    [politician.statements, proposals],
  )

  const [viewingSource, setViewingSource] = useState(false)
  const opener = useRef<HTMLElement | null>(null)
  const activeSourceId = selection?.sourceId ?? null
  const evidence = proposals
    .find((p) => p.group_key === selection?.proposalKey)
    ?.evidence.find(({ source }) => source.id === activeSourceId)
  const highlighted = evidence?.passages ?? []
  const source = evidence?.source ?? politician.sources.find((s) => s.id === activeSourceId)

  function viewSource(next: SourceSelection) {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSelection(next)
    setViewingSource(true)
  }

  useEffect(() => {
    if (!viewingSource) opener.current?.focus({ preventScroll: true })
  }, [viewingSource])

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

  const toolbar = viewingSource && (
    <>
      <Button
        autoFocus
        variant="secondary"
        className="shrink-0"
        onClick={() => setViewingSource(false)}
      >
        ← Back
      </Button>
      <span className="truncate text-sm" title={source?.url}>
        {source?.url}
      </span>
    </>
  )

  return (
    <Page toolbar={toolbar}>
      <div className="grid flex-1 min-h-0 grid-cols-1 grid-rows-1 lg:grid-cols-[min(50%,46rem)_1fr] wrap-anywhere">
        <div className={`flex flex-col min-w-0 ${viewingSource ? 'max-lg:hidden' : ''}`}>
          <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6 sm:space-y-8">
            {header}

            <SourcesSection
              sources={politician.sources}
              activeSourceId={activeSourceId}
              onViewSource={(source) => viewSource({ sourceId: source.id, proposalKey: null })}
              onAddSource={onAddSource}
            />

            {sections.map((section) => (
              <StatementSectionView
                key={section.property}
                section={section}
                decisions={decisions}
                onDecision={handleDecision}
                onViewSource={viewSource}
                activeSourceId={activeSourceId}
                onHighlight={setSelection}
                highlighted={highlighted}
              />
            ))}
          </div>

          <footer className="p-3 sm:p-6 border-t border-border space-y-3 max-h-[45dvh] overflow-y-auto">
            {footer(decisions)}
          </footer>
        </div>
        <section
          aria-label="Source"
          className={`flex flex-col min-w-0 lg:border-l lg:border-border ${viewingSource ? '' : 'max-lg:hidden'}`}
        >
          {selection ? (
            <SourceViewer
              key={selection.sourceId}
              src={sourceUrl(selection.sourceId)}
              passages={highlighted}
            />
          ) : (
            <CenteredCard emoji="📄" title="Select a Source">
              <p>Choose a source to read it alongside the proposals.</p>
            </CenteredCard>
          )}
        </section>
      </div>
    </Page>
  )
}
