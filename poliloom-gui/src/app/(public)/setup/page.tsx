'use client'

import { useEffect } from 'react'
import { useSession } from 'next-auth/react'
import Link from 'next/link'
import { CenteredMessage } from '@/components/layout/CenteredMessage'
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
    return <CenteredMessage emoji="⏳" title="Checking your Wikidata account" />
  }

  if (needsLogin || !reason) return null
  const { title, description } = messages[reason]
  const canVisit = reason !== 'unavailable'

  return (
    <CenteredMessage
      emoji={reason === 'missing' ? '👋' : '⏸️'}
      title={title}
      actions={
        <>
          {canVisit && (
            <a
              className="button button-primary button-large"
              target="_blank"
              rel="noopener noreferrer"
              href="https://www.wikidata.org/"
            >
              Go to Wikidata
            </a>
          )}
          <button
            className={`button button-large ${canVisit ? 'button-quiet' : 'button-primary'}`}
            onClick={() => update({ recheckWikidata: true })}
          >
            Check again
          </button>
          {session?.wikidata?.status === 'linked' && (
            <div className="flex flex-wrap justify-center gap-2">
              <Link className="button button-quiet" href="/tutorial">
                Try the tutorial
              </Link>
              <Link className="button button-quiet" href="/stats">
                View statistics
              </Link>
            </div>
          )}
        </>
      }
    >
      <p>{description}</p>
    </CenteredMessage>
  )
}
