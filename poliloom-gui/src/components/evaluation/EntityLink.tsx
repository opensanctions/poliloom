import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_label } from '@/lib/labels'
import type { TermLabels } from '@/types'

export function EntityLink({ qid, terms }: { qid: string; terms: TermLabels | null }) {
  const name = best_label(terms, useLabelLanguages(), qid)
  return (
    <a
      href={`https://www.wikidata.org/wiki/${qid}`}
      target="_blank"
      rel="noopener noreferrer"
      className="hover:underline"
    >
      {name} {name !== qid && <span className="text-foreground-muted font-normal">({qid})</span>}
    </a>
  )
}
