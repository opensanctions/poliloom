import { useState } from 'react'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_description, best_label } from '@/lib/labels'
import type { TermMaps } from '@/types'

function languageName(code: string, localized: Intl.DisplayNames) {
  try {
    const name = localized.of(code)
    const native = new Intl.DisplayNames(code, { type: 'language' }).of(code)
    return native === name ? name : `${native} (${name})`
  } catch {
    // Some Wikidata codes aren't valid Intl language tags.
    return code
  }
}

function EntityTerms({ terms }: { terms: TermMaps }) {
  const localized = new Intl.DisplayNames(useLabelLanguages(), { type: 'language' })
  const { labels, descriptions, aliases } = terms
  const codes = Object.keys({ ...labels, ...descriptions, ...aliases }).sort()

  return (
    <dl className="space-y-2 text-foreground-secondary">
      {codes.map((code) => (
        <div key={code}>
          <dt className="font-medium">{languageName(code, localized)}</dt>
          {labels[code] && (
            <dd lang={code} dir="auto">
              {labels[code]}
            </dd>
          )}
          {aliases[code]?.length > 0 && (
            <dd>
              Also known as: <bdi lang={code}>{aliases[code].join(', ')}</bdi>
            </dd>
          )}
          {descriptions[code] && (
            <dd lang={code} dir="auto" className="text-foreground-muted">
              {descriptions[code]}
            </dd>
          )}
        </div>
      ))}
    </dl>
  )
}

interface EntityProps {
  qid: string
  terms: TermMaps | null
  nameAs?: 'div' | 'h1'
}

export function Entity({ qid, terms, nameAs: Name = 'div' }: EntityProps) {
  const [open, setOpen] = useState(false)
  const languages = useLabelLanguages()
  const name = best_label(terms, languages, qid)
  const description = best_description(terms, languages)
  const hasTerms = terms && Object.values(terms).some((map) => Object.keys(map).length)
  const details =
    open && terms ? <EntityTerms terms={terms} /> : description && <p dir="auto">{description}</p>

  return (
    <div>
      <div className="flex items-center gap-1">
        <Name>
          <a
            href={`https://www.wikidata.org/wiki/${qid}`}
            target="_blank"
            rel="noopener noreferrer"
            className="hover:underline"
          >
            {name}{' '}
            {name !== qid && <span className="text-foreground-muted font-normal">({qid})</span>}
          </a>
        </Name>
        {hasTerms && (
          <button
            type="button"
            className="button button-quiet size-6 shrink-0 p-0"
            aria-label={`Languages for ${name}`}
            title="Labels, aliases and descriptions"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            <svg
              aria-hidden="true"
              className="size-5"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M2 5h12M8 3v2m4 0c-1 5-4 9-9 12m2-9c1 3 3 5 6 7m1 6 5-12 5 12m-8-4h6" />
            </svg>
          </button>
        )}
      </div>
      {details && <div className="text-sm font-normal text-foreground-muted">{details}</div>}
    </div>
  )
}
