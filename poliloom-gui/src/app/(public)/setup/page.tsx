'use client'

import { useEffect } from 'react'
import { useSession } from 'next-auth/react'
import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { useRouter } from 'next/navigation'
import { reviewRestriction } from '@/lib/wikidata/review'

const messages = {
  missing: {
    title: 'Visit Wikidata to get started',
    description:
      'Your Wikimedia account is not set up on Wikidata yet. Visit Wikidata while signed in to your existing Wikimedia account, then return here. You do not need to make an edit.',
  },
  verification: {
    title: 'Wikidata requires additional verification',
    description:
      'PoliLoom can’t publish your edits because Wikidata requires extra verification. This can happen if you’re new to Wikidata or haven’t edited recently. If you’re a returning contributor, making an edit directly on Wikidata may restore access. When you return, select “Check again”.',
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
}

export default function SetupPage() {
  const router = useRouter()
  const { data: session, status, update } = useSession()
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
  const { title, description } = messages[reason]
  const canVisit = reason !== 'unavailable'

  return (
    <CenteredCard emoji={reason === 'missing' ? '👋' : '⏸️'} title={title}>
      <p className="mb-6">{description}</p>
      <div className="flex flex-col gap-3">
        {canVisit && (
          <Button href="https://www.wikidata.org/" size="large" fullWidth>
            Go to Wikidata
          </Button>
        )}
        <Button
          onClick={() => update({ recheckWikidata: true })}
          variant={canVisit ? 'secondary' : 'primary'}
          size="large"
          fullWidth
        >
          Check again
        </Button>
        {session?.wikidata?.status === 'linked' && (
          <div className="flex flex-wrap justify-center gap-2">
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
