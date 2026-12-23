'use client'

import { signIn } from 'next-auth/react'
import { useSearchParams } from 'next/navigation'
import { PageActions, PageContent } from '@/components/layout/Page'
import { ExternalLink } from '@/components/ui/ExternalLink'

export default function LoginPage() {
  const callbackUrl = useSearchParams().get('redirect') || '/'
  return (
    <PageContent emoji="👋" title="Welcome to PoliLoom">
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
      <PageActions>
        <a
          className="button button-quiet button-large"
          target="_blank"
          rel="noopener noreferrer"
          href="https://www.wikidata.org/wiki/Special:CreateAccount"
        >
          Create account
        </a>
        <button
          className="button button-primary button-large"
          onClick={() => signIn('wikimedia', { callbackUrl })}
        >
          Sign in with Wikidata
        </button>
      </PageActions>
    </PageContent>
  )
}
