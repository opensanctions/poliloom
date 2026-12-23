'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import { fetchPolitician } from '@/lib/politicians'
import { PatchActionsResponse, Politician, ReviewSubmitPayload, SourceResponse } from '@/types'
import { useFilters } from '@/contexts/FilterContext'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_label } from '@/lib/labels'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { useEventStream } from '@/contexts/EventStreamContext'
import { isProcessingInterruption } from '@/components/evaluation/sourceStatus'
import { PoliticianHeader } from '@/components/evaluation/PoliticianHeader'
import { Button } from '@/components/ui/Button'
import {
  EvaluationView,
  FooterContext,
  useReview,
  findSelectionForSource,
} from '@/components/evaluation/EvaluationView'

interface PoliticianEvaluationProps {
  politician: Politician
}

export function PoliticianEvaluation({ politician: initial }: PoliticianEvaluationProps) {
  const router = useRouter()
  const { languageQids } = useFilters()
  const labelLanguages = useLabelLanguages()
  const { claimAndNavigate, isClaiming, redirectTo } = useClaimPolitician()

  useEffect(() => {
    if (redirectTo) router.replace(redirectTo)
  }, [router, redirectTo])

  const completedSourceIdsRef = useRef<Set<string>>(new Set())
  const [sourceProcessingFailed, setSourceProcessingFailed] = useState(false)

  // Only surface failures observed during this review; historical attempts
  // keep their per-source labels, but do not imply an ongoing problem.
  const noteSourceOutcome = (
    sourceId: string,
    source: Pick<SourceResponse, 'status' | 'http_status_code'>,
  ) => {
    if (source.status === 'done') {
      completedSourceIdsRef.current.add(sourceId)
      setSourceProcessingFailed(false)
    } else if (isProcessingInterruption(source)) {
      setSourceProcessingFailed(true)
    }
  }

  const [snapshot, setSnapshot] = useState<{ initial: Politician; data: Politician }>()
  const politician = snapshot?.initial === initial ? snapshot.data : initial
  const latestRefresh = useRef(0)
  const refreshSources = async (addedSourceId?: string) => {
    const request = ++latestRefresh.current
    // Automatic reads must not start another enrichment attempt.
    const params = new URLSearchParams({ enrich: 'false' })
    for (const qid of languageQids) params.append('languages', qid)
    try {
      const response = await fetchPolitician(`${politician.wikidata_id}?${params}`)
      if (!response) return
      if (!response.ok) throw new Error(`Failed to refresh sources: ${response.status}`)
      const data: Politician = await response.json()
      if (request !== latestRefresh.current) return
      // The added source may finish before the first refresh, even without SSE.
      const addedSource =
        addedSourceId && data.sources.find((source) => source.id === addedSourceId)
      if (addedSource) noteSourceOutcome(addedSource.id, addedSource)
      setSnapshot({ initial, data })
    } catch (error) {
      console.warn('Could not refresh politician sources', error)
    }
  }

  const review = useReview(politician, languageQids)
  const { proposals, setSelection } = review

  useEffect(() => {
    for (const sourceId of completedSourceIdsRef.current) {
      const next = findSelectionForSource(politician.sources, proposals, sourceId)
      completedSourceIdsRef.current.delete(sourceId)
      if (next) setSelection((current) => current ?? next)
    }
  }, [politician, proposals, setSelection])

  useEventStream('source_status', (event) => {
    if (redirectTo || !event.wikidata_ids.includes(politician.wikidata_id)) return
    noteSourceOutcome(event.source_id, event)
    return refreshSources()
  })

  const submit = useCallback(
    async (payload: ReviewSubmitPayload) => {
      const response = await fetchPolitician(politician.wikidata_id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })

      if (!response) return
      if (!response.ok) {
        throw new Error(`Failed to submit decisions: ${response.statusText}`)
      }

      const result: PatchActionsResponse = await response.json()
      if (!result.success || result.errors.length > 0) {
        router.refresh()
        return result
      }

      try {
        await claimAndNavigate()
      } catch (error) {
        router.refresh()
        throw error
      }
      return result
    },
    [politician.wikidata_id, claimAndNavigate, router],
  )

  const footer = ({
    decidedCount,
    isSubmitting,
    submit: submitDecisions,
    decisionErrors,
  }: FooterContext) => {
    const hasDecisions = decidedCount > 0
    const disabled = isSubmitting || isClaiming
    if (decisionErrors.length > 0) {
      return (
        <div className="flex justify-end">
          <Button onClick={claimAndNavigate} disabled={disabled} size="large">
            {isClaiming ? 'Loading...' : 'Next Politician'}
          </Button>
        </div>
      )
    }
    return (
      <div className="flex justify-end">
        {!hasDecisions ? (
          <Button onClick={submitDecisions} disabled={disabled} size="large">
            {isSubmitting ? 'Skipping...' : 'Skip Politician'}
          </Button>
        ) : (
          <Button onClick={submitDecisions} disabled={disabled} size="large">
            {isSubmitting ? 'Submitting...' : 'Submit Decisions & Next'}
          </Button>
        )}
      </div>
    )
  }

  if (redirectTo) return null

  return (
    <EvaluationView
      review={review}
      header={
        <PoliticianHeader
          name={best_label(politician.terms, labelLanguages, politician.wikidata_id)}
          wikidataId={politician.wikidata_id}
        />
      }
      onSubmit={submit}
      footer={footer}
      sourceProcessingFailed={sourceProcessingFailed}
      onAddSource={async (url) => {
        const response = await fetchPolitician(politician.wikidata_id, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url }),
        })
        if (!response) return
        if (!response.ok) {
          const data = await response.json().catch(() => null)
          throw new Error(data?.detail || `Failed to add source: ${response.statusText}`)
        }
        const created: SourceResponse = await response.json()
        await refreshSources(created.id)
      }}
    />
  )
}
