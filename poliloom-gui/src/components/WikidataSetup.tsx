'use client'

import { useEffect, useRef } from 'react'
import { useSession } from 'next-auth/react'
import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import type { ReviewRestriction } from '@/lib/wikidata/review'

const messages = {
  missing: {
    title: 'Visit Wikidata to get started',
    description:
      'Your Wikimedia account is not set up on Wikidata yet. Visit Wikidata while signed in to your existing Wikimedia account, then return here. You do not need to make an edit.',
  },
  verification: {
    title: 'Wikidata requires additional verification',
    description:
      'PoliLoom can’t publish your edits because Wikidata requires extra verification. This can happen if you’re new to Wikidata or haven’t edited recently. If you’re a returning contributor, making an edit directly on Wikidata may restore access. We’ll check again when you return to this tab.',
  },
  'no-edit': {
    title: 'Wikidata editing permission required',
    description:
      'Your account is connected, but Wikidata hasn’t given PoliLoom permission to edit on your behalf. Check your account permissions on Wikidata, then return here.',
  },
  blocked: {
    title: 'Wikidata has restricted your account',
    description:
      'Wikidata reports a block on your account. Review is paused until the restriction is lifted. Visit Wikidata for details.',
  },
  unavailable: {
    title: 'Wikidata verification unavailable',
    description: 'We could not verify your Wikidata account right now. Please try again.',
  },
  invalid: {
    title: 'Sign in again to continue',
    description:
      'Your session has expired. Sign in to the same account in another tab, then return here.',
  },
}

export function WikidataSetup({
  reason,
  inReview = false,
}: {
  reason: ReviewRestriction
  inReview?: boolean
}) {
  const { data: session, status, update } = useSession()
  const visitSession = useRef<typeof session | 'visiting'>(null)
  const { title, description } = messages[reason]
  const canVisit = reason !== 'unavailable' && reason !== 'invalid'

  useEffect(() => {
    // Another tab can update the session while the reviewer is on Wikidata.
    // Remember the session at the moment they actually return to this tab.
    const onVisibilityChange = () => {
      if (visitSession.current && document.visibilityState === 'visible') {
        visitSession.current = session
      }
    }
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => document.removeEventListener('visibilitychange', onVisibilityChange)
  }, [session])

  useEffect(() => {
    // Wait for SessionProvider's visibility-change read before updating the
    // cookie. Only recheck once, and only after following the Wikidata link.
    if (
      status === 'authenticated' &&
      document.visibilityState === 'visible' &&
      visitSession.current &&
      visitSession.current !== 'visiting' &&
      visitSession.current !== session
    ) {
      visitSession.current = null
      void update({ recheckWikidata: true })
    }
  }, [status, session, update])

  if (status === 'loading') {
    return <CenteredCard emoji="⏳" title="Checking your Wikidata account" />
  }

  return (
    <CenteredCard emoji={reason === 'missing' ? '👋' : '⏸️'} title={title}>
      <p className="mb-6">{description}</p>
      {inReview && (
        <p role="alert" className="mb-6">
          Your unsubmitted choices are kept only in this tab. Keep it open to resume your review.
        </p>
      )}
      <div className="flex flex-col gap-3">
        {canVisit && (
          <Button
            href="https://www.wikidata.org/"
            onClick={() => {
              visitSession.current = 'visiting'
            }}
            size="large"
            fullWidth
          >
            Go to Wikidata
          </Button>
        )}
        {reason === 'invalid' ? (
          <Button href="/login" target="_blank" rel="noopener noreferrer" size="large">
            Sign in
          </Button>
        ) : (
          <Button
            onClick={() => {
              visitSession.current = null
              void update({ recheckWikidata: true })
            }}
            variant={canVisit ? 'secondary' : 'primary'}
            size="large"
            fullWidth
          >
            Check again
          </Button>
        )}
        {!inReview && session?.wikidata?.status === 'linked' && (
          <div className="flex justify-center gap-2">
            <Button href="/tutorial" variant="secondary">
              Try the tutorial
            </Button>
            <Button href="/stats" variant="secondary">
              View statistics
            </Button>
          </div>
        )}
      </div>
    </CenteredCard>
  )
}
