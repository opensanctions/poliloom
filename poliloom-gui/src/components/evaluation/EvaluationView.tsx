'use client'

import { useState, useMemo, useCallback, ReactNode } from 'react'
import {
  type Action,
  type ActionEvidence,
  type PatchActionsResponse,
  type Politician,
  type ReviewSubmitPayload,
} from '@/types'
import {
  buildSubmission,
  proposalEvidence,
  reviewSections,
  type ProposalDecisions,
} from '@/lib/actions'
import { TwoPanel } from '@/components/layout/TwoPanel'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { StatementSectionView } from './StatementSectionView'
import { SourceViewer } from './SourceViewer'
import { SourcesSection } from './SourcesSection'

export type ReviewData = Pick<Politician, 'sources' | 'statements' | 'actions'>

function reviewEvidence(actions: Action[]) {
  const proposals = Map.groupBy(actions, (action) => action.group_key)
  return Array.from(proposals.values()).flatMap(proposalEvidence)
}

export function findInitialSelection(
  politician: ReviewData,
  languageQids: string[],
): ActionEvidence | null {
  const ready = reviewEvidence(politician.actions).filter(({ source }) => source.status === 'done')
  return (
    ready.find(({ source }) => source.language_qids.some((qid) => languageQids.includes(qid))) ??
    ready[0] ??
    null
  )
}

export function findSelectionForSource(
  politician: ReviewData,
  sourceId: string,
): ActionEvidence | null {
  const source = politician.sources.find((s) => s.id === sourceId)
  if (source?.status !== 'done') return null
  return (
    reviewEvidence(politician.actions).find((entry) => entry.source.id === sourceId) ?? {
      source,
      passages: [],
    }
  )
}

export interface FooterContext {
  decidedCount: number
  isSubmitting: boolean
  submit: () => void
  decisionErrors: string[]
}

interface EvaluationViewProps {
  politician: ReviewData
  header: ReactNode
  selection: ActionEvidence | null
  onSelectionChange: (selection: ActionEvidence | null) => void
  onSubmit?: (payload: ReviewSubmitPayload) => Promise<PatchActionsResponse | void>
  footer: (context: FooterContext) => ReactNode
  sourcesApiPath?: string
  sourceProcessingFailed?: boolean
  onAddSource?: (url: string) => Promise<void>
}

export function EvaluationView({
  politician,
  header,
  selection,
  onSelectionChange,
  onSubmit,
  footer,
  sourcesApiPath = '/api/sources',
  sourceProcessingFailed,
  onAddSource,
}: EvaluationViewProps) {
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [decisions, setDecisions] = useState<ProposalDecisions>({})
  const [decisionErrors, setDecisionErrors] = useState<string[]>([])
  const [submissionError, setSubmissionError] = useState<string | null>(null)

  const sections = useMemo(
    () => reviewSections(politician.statements, politician.actions),
    [politician.statements, politician.actions],
  )

  const decidedCount = politician.actions.filter(
    (action) => decisions[action.group_key] !== undefined,
  ).length

  const handleDecision = useCallback((proposal: Action[], isAccepted: boolean) => {
    const key = proposal[0].group_key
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

  const leftPanel = (
    <div className="grid grid-rows-[1fr_auto] h-full">
      <div className="overflow-y-auto min-h-0 p-6">
        <div className="flex flex-col gap-8">
          {header}

          <SourcesSection
            sources={politician.sources}
            activeSourceId={selection?.source.id ?? null}
            processingFailed={sourceProcessingFailed}
            onViewSource={(source) => onSelectionChange({ source, passages: [] })}
            onAddSource={onAddSource}
          />

          {sections.map((section) => (
            <StatementSectionView
              key={section.property}
              section={section}
              decisions={decisions}
              onDecision={handleDecision}
              onViewSource={onSelectionChange}
              selection={selection}
            />
          ))}
        </div>
      </div>

      <div className="p-6 border-t border-border space-y-3">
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
      </div>
    </div>
  )

  const rightPanel = selection ? (
    <SourceViewer
      key={selection.source.id}
      pageId={selection.source.id}
      apiBasePath={sourcesApiPath}
      passages={selection.passages}
    />
  ) : (
    <CenteredCard emoji="📄" title="Select a Source">
      <p>Click &ldquo;View&rdquo; on any item to see the source page</p>
    </CenteredCard>
  )

  return <TwoPanel left={leftPanel} right={rightPanel} />
}
