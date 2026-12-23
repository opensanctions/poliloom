'use client'

import { usePathname } from 'next/navigation'
import { Page, PageActions, PageContent } from '@/components/layout/Page'
import Link from 'next/link'
import { ExternalLink } from '@/components/ui/ExternalLink'

export default function NotFound() {
  const qid = usePathname().match(/^\/politician\/(Q\d+)$/)?.[1]
  return (
    <Page>
      <PageContent emoji="🔍" title="Not found">
        <p>
          This person isn&apos;t in PoliLoom. We import humans with{' '}
          <ExternalLink href="https://www.wikidata.org/wiki/Property:P106">occupation</ExternalLink>{' '}
          <ExternalLink href="https://www.wikidata.org/wiki/Q82955">politician</ExternalLink> or a{' '}
          <ExternalLink href="https://www.wikidata.org/wiki/Property:P39">
            position held
          </ExternalLink>{' '}
          we track. If you can add one of these on Wikidata, they&apos;ll appear here on the next
          import.
        </p>
        <PageActions>
          <Link className="button button-quiet button-large" href="/">
            Return home
          </Link>
          {qid && (
            <a
              className="button button-primary button-large"
              target="_blank"
              rel="noopener noreferrer"
              href={`https://www.wikidata.org/wiki/${qid}`}
            >
              View on Wikidata
            </a>
          )}
        </PageActions>
      </PageContent>
    </Page>
  )
}
