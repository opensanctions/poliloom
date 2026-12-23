import { ExternalLink } from '@/components/ui/ExternalLink'

const WIKIDATA_CONTRIBUTIONS_URL =
  process.env.NEXT_PUBLIC_WIKIDATA_CONTRIBUTIONS_URL ||
  'https://www.wikidata.org/w/index.php?hidebots=1&hidecategorization=1&tagfilter=OAuth+CID%3A+14283&limit=500&days=30&title=Special%3ARecentChanges&urlversion=2'

export function Footer() {
  return (
    <footer className="flex flex-wrap items-center justify-center gap-x-6 gap-y-3 px-4 py-8 text-sm">
      <ExternalLink href="https://www.opensanctions.org/impressum/">Impressum</ExternalLink>
      <ExternalLink href="https://github.com/opensanctions/poliloom/issues">Issues</ExternalLink>
      <ExternalLink href={WIKIDATA_CONTRIBUTIONS_URL}>View Wikidata contributions</ExternalLink>
    </footer>
  )
}
