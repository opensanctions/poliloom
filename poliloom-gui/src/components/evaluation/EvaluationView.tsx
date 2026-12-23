'use client'

import { useEffect, useRef, useState, useMemo, useCallback, ReactNode } from 'react'
import {
  type SourceResponse,
  type PatchActionsResponse,
  type Politician,
  type ReviewSubmitPayload,
} from '@/types'
import {
  buildSubmission,
  reviewProposals,
  type Proposal,
  type SourceSelection,
  reviewSections,
  type ProposalDecisions,
} from '@/lib/actions'
import { Page } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { StatementSectionView } from './StatementSectionView'
import { SourceViewer } from './SourceViewer'
import { SourcesSection } from './SourcesSection'

export type ReviewData = Pick<Politician, 'sources' | 'statements' | 'actions'>

export function findInitialSelection(
  proposals: Proposal[],
  languageQids: string[],
): SourceSelection | null {
  let first = null
  for (const proposal of proposals) {
    for (const { source } of proposal.evidence) {
      if (source.status !== 'done') continue
      const selection = { sourceId: source.id, proposalKey: proposal.group_key }
      if (source.language_qids.some((qid) => languageQids.includes(qid))) return selection
      first ??= selection
    }
  }
  return first
}

export function findSelectionForSource(
  sources: SourceResponse[],
  proposals: Proposal[],
  sourceId: string,
): SourceSelection | null {
  if (sources.find((s) => s.id === sourceId)?.status !== 'done') return null
  const proposal = proposals.find((p) => p.evidence.some(({ source }) => source.id === sourceId))
  return { sourceId, proposalKey: proposal?.group_key ?? null }
}

export function useReview(politician: ReviewData, languageQids: string[]) {
  const proposals = useMemo(() => reviewProposals(politician.actions), [politician.actions])
  const [selection, setSelection] = useState(() => findInitialSelection(proposals, languageQids))
  return { politician, proposals, selection, setSelection }
}

export interface FooterContext {
  decidedCount: number
  isSubmitting: boolean
  submit: () => void
  decisionErrors: string[]
}

interface EvaluationViewProps {
  review: ReturnType<typeof useReview>
  header: ReactNode
  onSubmit?: (payload: ReviewSubmitPayload) => Promise<PatchActionsResponse | void>
  footer: (context: FooterContext) => ReactNode
  sourceUrl?: (id: string) => string
  sourceProcessingFailed?: boolean
  onAddSource?: (url: string) => Promise<void>
}

export function EvaluationView({
  review: { politician, proposals, selection, setSelection },
  header,
  onSubmit,
  footer,
  sourceUrl = (id) => `/api/sources/${id}/html`,
  sourceProcessingFailed,
  onAddSource,
}: EvaluationViewProps) {
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [decisions, setDecisions] = useState<ProposalDecisions>({})
  const [decisionErrors, setDecisionErrors] = useState<string[]>([])
  const [submissionError, setSubmissionError] = useState<string | null>(null)

  const sections = useMemo(
    () => reviewSections(politician.statements, proposals),
    [politician.statements, proposals],
  )

  const [viewingSource, setViewingSource] = useState(false)
  const opener = useRef<HTMLElement | null>(null)
  const activeSourceId = selection?.sourceId ?? null
  const source = politician.sources.find((s) => s.id === activeSourceId)
  const highlighted =
    proposals
      .find((p) => p.group_key === selection?.proposalKey)
      ?.evidence.find(({ source }) => source.id === activeSourceId)?.passages ?? []

  function viewSource(next: SourceSelection) {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSelection(next)
    setViewingSource(true)
  }

  useEffect(() => {
    if (!viewingSource) opener.current?.focus({ preventScroll: true })
  }, [viewingSource])

  const decidedCount = politician.actions.filter(
    (action) => decisions[action.group_key] !== undefined,
  ).length

  const handleDecision = useCallback((key: string, isAccepted: boolean) => {
    setDecisions((prev) => {
      const next = { ...prev }
      if (next[key] === isAccepted) {
        delete next[key]
      } else {
        next[key] = isAccepted
      }
      return next
    })
  }, [])

  const submit = useCallback(async () => {
    if (!onSubmit) return
    setIsSubmitting(true)
    setSubmissionError(null)
    try {
      const result = await onSubmit(buildSubmission(politician.actions, decisions))
      setDecisions({})
      if (result && (!result.success || result.errors.length > 0)) {
        setDecisionErrors(result.errors.length > 0 ? result.errors : [result.message])
      } else {
        setDecisionErrors([])
      }
    } catch (error) {
      setSubmissionError(
        error instanceof Error ? error.message : 'Error submitting decisions. Please try again.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }, [onSubmit, politician.actions, decisions])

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
              processingFailed={sourceProcessingFailed}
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
            {submissionError && (
              <p role="alert" className="text-danger-foreground">
                {submissionError}
              </p>
            )}
            {decisionErrors.length > 0 && (
              <div
                role="alert"
                className="rounded-md border border-danger-foreground bg-danger-muted p-4"
              >
                <ul className="list-disc list-inside space-y-1 text-sm text-danger-foreground">
                  {decisionErrors.map((error, index) => (
                    <li key={index}>{error}</li>
                  ))}
                </ul>
              </div>
            )}
            {footer({ decidedCount, isSubmitting, submit, decisionErrors })}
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
              <p>Click &ldquo;View&rdquo; on any item to see the source page</p>
            </CenteredCard>
          )}
        </section>
      </div>
    </Page>
  )
}
