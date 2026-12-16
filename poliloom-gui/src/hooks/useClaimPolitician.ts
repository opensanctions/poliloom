'use client'

import { useCallback, useState } from 'react'
import { useSession } from 'next-auth/react'
import { reviewPaused, reviewRestriction } from '@/lib/wikidata/review'
import { useRouter } from 'next/navigation'
import { useFilters } from '@/contexts/FilterContext'
import type { ClaimPoliticianResponse } from '@/types'

export function useClaimPolitician() {
  const router = useRouter()
  const { data: session, update } = useSession()
  const restriction = session && reviewRestriction(session.wikidata)
  const { languageQids, countryQids } = useFilters()
  const [isClaiming, setIsClaiming] = useState(false)

  const claimAndNavigate = useCallback(async () => {
    if (restriction) {
      router.push('/setup')
      return
    }
    setIsClaiming(true)
    try {
      const searchParams = new URLSearchParams()
      for (const qid of languageQids) searchParams.append('languages', qid)
      for (const qid of countryQids) searchParams.append('countries', qid)
      const query = searchParams.toString()

      const response = await fetch(`/api/politicians/claim${query ? `?${query}` : ''}`, {
        method: 'POST',
      })
      if (response.status === 401) {
        router.push('/login')
        return
      }
      if (await reviewPaused(response)) {
        // The proxy may have refreshed the token since the last session read.
        await update()
        router.push('/setup')
        return
      }
      if (!response.ok) {
        throw new Error(`Failed to claim politician: ${response.statusText}`)
      }

      const data: ClaimPoliticianResponse = await response.json()
      router.push(data.wikidata_id ? `/politician/${data.wikidata_id}` : '/?empty=1')
      return data.wikidata_id
    } finally {
      setIsClaiming(false)
    }
  }, [router, languageQids, countryQids, restriction, update])

  return { claimAndNavigate, isClaiming, restriction }
}
