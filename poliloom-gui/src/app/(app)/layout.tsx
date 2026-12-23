import { headers } from 'next/headers'
import { EventStreamProvider } from '@/contexts/EventStreamContext'
import { FilterProvider } from '@/contexts/FilterContext'
import { LabelLanguageProvider } from '@/contexts/LabelLanguageContext'
import { DecisionCountProvider } from '@/components/layout/DecisionCountButton'
import { getDecisionCount, getSettings } from '@/lib/api-auth'
import { parseAcceptLanguage } from '@/lib/detectAcceptLanguage'
import { getFilterCountryQids } from '@/lib/filters'

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [decisionCount, settings, initialCountryQids, labelLanguages] = await Promise.all([
    getDecisionCount(),
    getSettings(),
    getFilterCountryQids(),
    parseAcceptLanguage((await headers()).get('accept-language')),
  ])

  return (
    <LabelLanguageProvider languages={labelLanguages}>
      <FilterProvider
        languageQids={settings.reading_language_qids}
        initialCountryQids={initialCountryQids}
      >
        <EventStreamProvider>
          <DecisionCountProvider initialCount={decisionCount}>{children}</DecisionCountProvider>
        </EventStreamProvider>
      </FilterProvider>
    </LabelLanguageProvider>
  )
}
