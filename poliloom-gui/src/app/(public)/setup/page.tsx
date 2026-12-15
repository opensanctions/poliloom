'use client'

import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { useSession } from 'next-auth/react'
import { useRouter } from 'next/navigation'
import { useEffect, useRef } from 'react'

export default function SetupPage() {
  const { data: session, status, update } = useSession()
  const router = useRouter()
  const wikidataStatus = session?.wikidata?.status
  const needsLogin =
    status === 'unauthenticated' || !!session?.error || wikidataStatus === 'invalid'
  const linked = wikidataStatus === 'linked'
  const missing = status === 'authenticated' && !needsLogin && wikidataStatus === 'missing'
  const visitSession = useRef<typeof session>(null)

  useEffect(() => {
    if (status === 'loading') return
    if (needsLogin) router.replace('/login')
    else if (linked) router.replace('/')
    // SessionProvider reads the cookie again when this tab becomes visible.
    // Wait for that read before requesting a fresh check so the two don't race.
    else if (missing && visitSession.current && visitSession.current !== session) {
      visitSession.current = null
      void update({ recheckWikidata: true })
    }
  }, [status, needsLogin, linked, missing, router, session, update])

  if (status === 'loading') {
    return <CenteredCard emoji="⏳" title="Checking your Wikidata account" />
  }
  if (needsLogin || linked) return null

  return (
    <CenteredCard
      emoji={missing ? '👋' : '⏳'}
      title={missing ? 'Visit Wikidata to get started' : 'Wikidata verification unavailable'}
    >
      <p className="mb-6">
        {missing
          ? 'Your Wikimedia account is not set up on Wikidata yet. Visit Wikidata while signed in to your existing Wikimedia account, then return here. You do not need to make an edit.'
          : 'We could not verify your Wikidata account right now. Please try again.'}
      </p>
      <div className="flex flex-col gap-3">
        {missing && (
          <Button
            href="https://www.wikidata.org/"
            onClick={() => {
              visitSession.current = session
            }}
            size="large"
            fullWidth
          >
            Go to Wikidata
          </Button>
        )}
        <Button
          onClick={() => {
            visitSession.current = null
            void update({ recheckWikidata: true })
          }}
          variant={missing ? 'secondary' : 'primary'}
          size="large"
          fullWidth
        >
          Check again
        </Button>
      </div>
    </CenteredCard>
  )
}
