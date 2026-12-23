import { headers } from 'next/headers'
import { getLanguages, getCountries, getSettings } from '@/lib/api-auth'
import { parseAcceptLanguage } from '@/lib/detectAcceptLanguage'
import { suggestLanguageQids } from '@/lib/filters'
import { best_label } from '@/lib/labels'
import { HomeContent } from './HomeContent'

export default async function Home() {
  const [languages, countries, settings, requestHeaders] = await Promise.all([
    getLanguages(),
    getCountries(),
    getSettings(),
    headers(),
  ])
  const preferred = parseAcceptLanguage(requestHeaders.get('accept-language'))
  const suggestions = settings.reading_language_qids ? [] : await suggestLanguageQids()

  const languageOptions = languages.map(
    ({ wikidata_id, terms, wikimedia_code, iso_639_1, iso_639_3 }) => ({
      qid: wikidata_id,
      label: best_label(terms, preferred, wikidata_id),
      nativeName: [wikimedia_code, iso_639_1, iso_639_3]
        .map((code) => (code ? terms.labels[code] : undefined))
        .find(Boolean),
    }),
  )
  // The catalogue only lists languages with sources. Keep old choices removable.
  for (const qid of settings.reading_language_qids ?? []) {
    if (!languageOptions.some((option) => option.qid === qid)) {
      languageOptions.push({ qid, label: qid, nativeName: undefined })
    }
  }

  return (
    <HomeContent
      languages={languageOptions}
      suggestions={suggestions}
      countries={countries.map(({ wikidata_id, terms }) => ({
        qid: wikidata_id,
        label: best_label(terms, preferred, wikidata_id),
      }))}
      tutorialCompleted={settings.tutorial_completed}
    />
  )
}
