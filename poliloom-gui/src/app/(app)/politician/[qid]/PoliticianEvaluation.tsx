'use client'

import { useEffect, useRef, useState, useTransition } from 'react'
import { useRouter } from 'next/navigation'
import { fetchPolitician } from '@/lib/politicians'
import type { PatchActionsResponse, Politician, ReviewSubmitPayload } from '@/types'
import { useFilters } from '@/contexts/FilterContext'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_label } from '@/lib/labels'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { useEventStream } from '@/contexts/EventStreamContext'
import { buildSubmission } from '@/lib/actions'
import { PoliticianHeader } from '@/components/evaluation/PoliticianHeader'
import { Button } from '@/components/ui/Button'
import { EvaluationView } from '@/components/evaluation/EvaluationView'

interface PoliticianEvaluationProps {
  politician: Politician
}

export function PoliticianEvaluation({ politician: initial }: PoliticianEvaluationProps) {
  const router = useRouter()
  const { languageQids } = useFilters()
  const labelLanguages = useLabelLanguages()
  const { claimAndNavigate, redirectTo } = useClaimPolitician()

  useEffect(() => {
    if (redirectTo) router.replace(redirectTo)
  }, [router, redirectTo])

  const [snapshot, setSnapshot] = useState<{ initial: Politician; data: Politician }>()
  const politician = snapshot?.initial === initial ? snapshot.data : initial
  const latestRefresh = useRef(0)
  const refreshSources = async () => {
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
      setSnapshot({ initial, data })
    } catch (error) {
      console.warn('Could not refresh politician sources', error)
    }
  }

  useEventStream('source_status', (event) => {
    if (!redirectTo && event.wikidata_ids.includes(politician.wikidata_id)) return refreshSources()
  })

  const [pending, startTransition] = useTransition()
  const [submitted, setSubmitted] = useState(false)
  const [errors, setErrors] = useState<string[]>([])

  async function submit(payload: ReviewSubmitPayload) {
    setErrors([])
    try {
      if (!submitted) {
        const response = await fetchPolitician(politician.wikidata_id, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })
        if (!response) return
        if (!response.ok) throw new Error(`Failed to submit decisions: ${response.statusText}`)

        const result: PatchActionsResponse = await response.json()
        // Decisions are recorded even if some actions were no longer pending.
        setSubmitted(true)
        if (result.errors.length) {
          setErrors(result.errors)
          router.refresh()
          return
        }
      }
      await claimAndNavigate()
    } catch (error) {
      setErrors([error instanceof Error ? error.message : 'Please try again.'])
    }
  }

  if (redirectTo) return null

  return (
    <EvaluationView
      politician={politician}
      header={
        <PoliticianHeader
          name={best_label(politician.terms, labelLanguages, politician.wikidata_id)}
          wikidataId={politician.wikidata_id}
        />
      }
      footer={(decisions) => {
        const payload = buildSubmission(politician.actions, decisions)
        const label = submitted
          ? 'Next Politician'
          : payload.actions.length
            ? 'Submit Decisions & Next'
            : 'Skip Politician'
        return (
          <>
            {errors.length > 0 && (
              <ul role="alert" className="space-y-1 text-sm text-danger-foreground">
                {errors.map((error, index) => (
                  <li key={index}>{error}</li>
                ))}
              </ul>
            )}
            <div className="flex justify-end">
              <Button
                onClick={() => startTransition(() => submit(payload))}
                disabled={pending}
                size="large"
              >
                {pending ? 'Loading...' : label}
              </Button>
            </div>
          </>
        )
      }}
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
        await refreshSources()
      }}
    />
  )
}
