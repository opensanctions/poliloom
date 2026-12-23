'use client'

import { signIn } from 'next-auth/react'
import { useSearchParams } from 'next/navigation'
import { CenteredMessage } from '@/components/layout/CenteredMessage'
import { ExternalLink } from '@/components/ui/ExternalLink'

export default function LoginPage() {
  const callbackUrl = useSearchParams().get('redirect') || '/'
  return (
    <CenteredMessage
      emoji="👋"
      title="Welcome to PoliLoom"
      actions={
        <>
          <button
            className="button button-primary button-large"
            onClick={() => signIn('wikimedia', { callbackUrl })}
          >
            Sign in with Wikidata
          </button>
          <a
            className="button button-quiet button-large"
            target="_blank"
            rel="noopener noreferrer"
            href="https://www.wikidata.org/wiki/Special:CreateAccount"
          >
            Create account
          </a>
        </>
      }
    >
      <p>
        Help weave political data into{' '}
        <ExternalLink href="https://www.wikidata.org/wiki/Wikidata:Introduction">
          Wikidata
        </ExternalLink>
        . Learn{' '}
        <ExternalLink href="https://everypolitician.org/about/contribute/poliloom/">
          what PoliLoom is
        </ExternalLink>
        .
      </p>
    </CenteredMessage>
  )
}
