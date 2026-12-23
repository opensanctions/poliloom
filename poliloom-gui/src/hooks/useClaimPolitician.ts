'use client'

import { useSession } from 'next-auth/react'
import { fetchPolitician } from '@/lib/politicians'
import { reviewRestriction } from '@/lib/wikidata/review'
import { useRouter } from 'next/navigation'
import { useFilters } from '@/contexts/FilterContext'
import type { ClaimPoliticianResponse } from '@/types'

export function useClaimPolitician() {
  const router = useRouter()
  const { data: session, status } = useSession()
  const restriction =
    status === 'unauthenticated' || session?.error
      ? 'invalid'
      : session && reviewRestriction(session.wikidata)
  const redirectTo = restriction === 'invalid' ? '/login' : restriction ? '/setup' : null
  const { languageQids, countryQids } = useFilters()

  async function claimAndNavigate() {
    if (redirectTo) {
      router.push(redirectTo)
      return
    }
    if (!languageQids) {
      router.push('/')
      return
    }
    const searchParams = new URLSearchParams()
    for (const qid of languageQids) searchParams.append('languages', qid)
    for (const qid of countryQids) searchParams.append('countries', qid)

    const response = await fetchPolitician(`claim?${searchParams}`, {
      method: 'POST',
    })
    if (!response) return
    if (!response.ok) {
      throw new Error(`Failed to claim politician: ${response.statusText}`)
    }

    const data: ClaimPoliticianResponse = await response.json()
    router.push(data.wikidata_id ? `/politician/${data.wikidata_id}` : '/?empty=1')
  }

  return { claimAndNavigate, redirectTo }
}
