'use client'

import { useEffect, useRef, useState, useMemo, type ReactNode } from 'react'
import type { Politician } from '@/types'
import {
  reviewProposals,
  reviewSections,
  type Proposal,
  type SourceSelection,
  type ProposalDecisions,
} from '@/lib/actions'
import { Page } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { SourceNavigation } from './SourceNavigation'
import { StatementSectionView } from './StatementSectionView'
import { SourceViewer } from './SourceViewer'
import { SourcesSection } from './SourcesSection'

export type ReviewData = Pick<Politician, 'sources' | 'statements' | 'actions'>

function firstSelection(
  proposals: Proposal[],
  sources: ReviewData['sources'],
): SourceSelection | null {
  for (const proposal of proposals) {
    const evidence = proposal.evidence.find(({ source }) => source.status === 'done')
    if (evidence) return { sourceId: evidence.source.id, proposalKey: proposal.group_key }
  }
  const source = sources.find((source) => source.status === 'done')
  return source ? { sourceId: source.id, proposalKey: null } : null
}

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
  sourceUrl = (id) => `/api/sources/${id}/html`,
  onAddSource,
}: EvaluationViewProps) {
  const [decisions, setDecisions] = useState<ProposalDecisions>({})
  const [selection, setSelection] = useState<SourceSelection | null>(null)
  const sections = useMemo(
    () => reviewSections(politician.statements, reviewProposals(politician.actions)),
    [politician.statements, politician.actions],
  )
  const proposals = sections.flatMap(({ items }) => items.flatMap((item) => item.proposals))
  const sources = politician.sources.toSorted((a, b) => a.url.localeCompare(b.url))

  if (!selection) {
    const initial = firstSelection(proposals, sources)
    if (initial) setSelection(initial)
  }

  const [viewingSource, setViewingSource] = useState(false)
  const opener = useRef<HTMLElement | null>(null)
  const activeSourceId = selection?.sourceId ?? null
  const evidence = proposals
    .find((p) => p.group_key === selection?.proposalKey)
    ?.evidence.find(({ source }) => source.id === activeSourceId)
  const source = evidence?.source ?? sources.find((s) => s.id === activeSourceId)

  function highlight(proposal: Proposal) {
    if (activeSourceId && proposal.evidence.some(({ source }) => source.id === activeSourceId)) {
      setSelection({ sourceId: activeSourceId, proposalKey: proposal.group_key })
    }
  }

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
        variant="quiet"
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
            <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
            <SourceNavigation value={{ selection, viewSource, highlight }}>
              <SourcesSection sources={sources} onAddSource={onAddSource} />

              {sections.map((section) => (
                <StatementSectionView
                  key={section.property}
                  section={section}
                  decisions={decisions}
                  onDecision={handleDecision}
                />
              ))}
            </SourceNavigation>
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
              passages={evidence?.passages ?? []}
            />
          ) : (
            <p className="m-auto max-w-sm p-6 text-center text-foreground-muted">
              Choose a source to read it alongside the proposals.
            </p>
          )}
        </section>
      </div>
    </Page>
  )
}
