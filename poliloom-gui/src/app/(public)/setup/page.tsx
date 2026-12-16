'use client'

import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { useSession } from 'next-auth/react'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { WikidataSetup } from '@/components/WikidataSetup'
import { reviewRestriction } from '@/lib/wikidata/review'

export default function SetupPage() {
  const { data: session, status } = useSession()
  const router = useRouter()
  const reason = reviewRestriction(session?.wikidata)
  const needsLogin = status === 'unauthenticated' || !!session?.error || reason === 'invalid'

  useEffect(() => {
    if (status === 'loading') return
    if (needsLogin) router.replace('/login')
    else if (!reason) router.replace('/')
  }, [status, needsLogin, reason, router])

  if (status === 'loading') {
    return <CenteredCard emoji="⏳" title="Checking your Wikidata account" />
  }
  if (needsLogin || !reason) return null
  return <WikidataSetup reason={reason} />
}
