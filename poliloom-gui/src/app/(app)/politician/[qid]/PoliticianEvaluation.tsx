'use client'

import { Activity, useCallback, useEffect, useRef, useState } from 'react'
import { useSession } from 'next-auth/react'
import { WikidataSetup } from '@/components/WikidataSetup'
import { reviewPaused } from '@/lib/wikidata/review'
import { useRouter } from 'next/navigation'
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
  SourceSelection,
  findInitialSelection,
  findSelectionForSource,
} from '@/components/evaluation/EvaluationView'

interface PoliticianEvaluationProps {
  politician: Politician
}

export function PoliticianEvaluation({ politician: initial }: PoliticianEvaluationProps) {
  const router = useRouter()
  const { languageQids } = useFilters()
  const labelLanguages = useLabelLanguages()
  const { claimAndNavigate, isClaiming, restriction } = useClaimPolitician()
  const { data: session, status, update } = useSession()
  const [refusal, setRefusal] = useState<{
    session: typeof session
    reason: 'invalid' | 'unavailable'
  }>()
  const pause =
    status === 'unauthenticated' || session?.error
      ? 'invalid'
      : (restriction ?? (refusal && session === refusal.session ? refusal.reason : null))

  const refused = useCallback(
    async (response: Response) => {
      if (response.status !== 401 && !(await reviewPaused(response))) return false
      // Keep the draft mounted, even if reading the refreshed cookie fails.
      setRefusal({ session, reason: response.status === 401 ? 'invalid' : 'unavailable' })
      await update()
      return true
    },
    [session, update],
  )

  const pendingSourceIdsRef = useRef<Set<string>>(new Set())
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
    } else if (source.status !== 'processing') {
      pendingSourceIdsRef.current.delete(sourceId)
      if (isProcessingInterruption(source)) setSourceProcessingFailed(true)
    }
  }

  // A page refresh can redirect to /setup and discard unsaved choices if the
  // token refreshes. Load source updates through the guarded JSON route instead.
  const [snapshot, setSnapshot] = useState<{ initial: Politician; data: Politician }>()
  const politician = snapshot?.initial === initial ? snapshot.data : initial
  const latestRefresh = useRef(0)
  const refreshSources = async (addedSourceId?: string) => {
    const request = ++latestRefresh.current
    // Automatic reads must not start another enrichment attempt.
    const params = new URLSearchParams({ enrich: 'false' })
    for (const qid of languageQids) params.append('languages', qid)
    try {
      const response = await fetch(`/api/politicians/${politician.wikidata_id}?${params}`)
      if (await refused(response)) return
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

  const [selection, setSelection] = useState<SourceSelection | null>(() =>
    findInitialSelection(politician, languageQids),
  )

  useEffect(() => {
    for (const sourceId of completedSourceIdsRef.current) {
      const next = findSelectionForSource(politician, sourceId)
      completedSourceIdsRef.current.delete(sourceId)
      if (!next) continue
      // A source the user just added takes over the view; otherwise only fill
      // an empty view so an ingestion result never replaces what is being read.
      if (pendingSourceIdsRef.current.delete(sourceId)) {
        setSelection(next)
      } else {
        setSelection((current) => current ?? next)
      }
    }
  }, [politician])

  useEventStream(
    'source_status',
    (event) => {
      if (pause || !event.wikidata_ids.includes(politician.wikidata_id)) return
      noteSourceOutcome(event.source_id, event)
      return refreshSources()
    },
    [politician.wikidata_id],
  )

  const submit = useCallback(
    async (payload: ReviewSubmitPayload) => {
      const response = await fetch(`/api/politicians/${politician.wikidata_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })

      if (await refused(response)) {
        throw new Error(
          'Your decisions were not submitted. Check your choices before submitting again.',
        )
      }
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
    [politician.wikidata_id, claimAndNavigate, router, refused],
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
          <Button onClick={claimAndNavigate} disabled={disabled} className="px-6 py-3">
            {isClaiming ? 'Loading...' : 'Next Politician'}
          </Button>
        </div>
      )
    }
    return (
      <div className="flex justify-end">
        {!hasDecisions ? (
          <Button onClick={submitDecisions} disabled={disabled} className="px-6 py-3">
            {isSubmitting ? 'Skipping...' : 'Skip Politician'}
          </Button>
        ) : (
          <Button onClick={submitDecisions} disabled={disabled} className="px-6 py-3">
            {isSubmitting ? 'Submitting...' : 'Submit Decisions & Next'}
          </Button>
        )}
      </div>
    )
  }

  return (
    <>
      {pause && <WikidataSetup reason={pause} inReview />}
      <Activity mode={pause ? 'hidden' : 'visible'}>
        <EvaluationView
          politician={politician}
          header={
            <PoliticianHeader
              name={best_label(politician.terms, labelLanguages, politician.wikidata_id)}
              wikidataId={politician.wikidata_id}
            />
          }
          selection={selection}
          onSelectionChange={setSelection}
          onSubmit={submit}
          footer={footer}
          sourceProcessingFailed={sourceProcessingFailed}
          onAddSource={async (url) => {
            const response = await fetch(`/api/politicians/${politician.wikidata_id}`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ url }),
            })
            if (await refused(response)) throw new Error('Source not added. Please try again.')
            if (!response.ok) {
              const data = await response.json().catch(() => null)
              throw new Error(data?.detail || `Failed to add source: ${response.statusText}`)
            }
            const created: SourceResponse = await response.json()
            pendingSourceIdsRef.current.add(created.id)
            await refreshSources(created.id)
          }}
        />
      </Activity>
    </>
  )
}
