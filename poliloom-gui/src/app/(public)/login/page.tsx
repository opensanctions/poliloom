'use client'

import { signIn } from 'next-auth/react'
import { useSearchParams } from 'next/navigation'
import { CenteredMessage } from '@/components/layout/CenteredMessage'
import { Button } from '@/components/ui/Button'
import { ExternalLink } from '@/components/ui/ExternalLink'

export default function LoginPage() {
  const callbackUrl = useSearchParams().get('redirect') || '/'
  return (
    <CenteredMessage
      emoji="👋"
      title="Welcome to PoliLoom"
      actions={
        <>
          <Button onClick={() => signIn('wikimedia', { callbackUrl })} size="large">
            Sign in with Wikidata
          </Button>
          <Button
            href="https://www.wikidata.org/wiki/Special:CreateAccount"
            variant="quiet"
            size="large"
          >
            Create account
          </Button>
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
