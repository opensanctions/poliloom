import { headers } from 'next/headers'
import { SettingsProvider } from '@/contexts/SettingsContext'
import { EventStreamProvider } from '@/contexts/EventStreamContext'
import { FilterProvider } from '@/contexts/FilterContext'
import { LabelLanguageProvider } from '@/contexts/LabelLanguageContext'
import { DecisionCountProvider } from '@/components/layout/DecisionCountButton'
import { getSettings, getDecisionCount } from '@/lib/api-auth'
import { parseAcceptLanguage } from '@/lib/detectAcceptLanguage'
import { resolveLanguageQids, getFilterCountryQids } from '@/lib/filters'

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [settings, decisionCount, initialLanguageQids, initialCountryQids, labelLanguages] =
    await Promise.all([
      getSettings(),
      getDecisionCount(),
      resolveLanguageQids(),
      getFilterCountryQids(),
      parseAcceptLanguage((await headers()).get('accept-language')),
    ])

  return (
    <LabelLanguageProvider languages={labelLanguages}>
      <SettingsProvider initialSettings={settings}>
        <FilterProvider
          initialLanguageQids={initialLanguageQids}
          initialCountryQids={initialCountryQids}
        >
          <EventStreamProvider>
            <DecisionCountProvider initialCount={decisionCount}>{children}</DecisionCountProvider>
          </EventStreamProvider>
        </FilterProvider>
      </SettingsProvider>
    </LabelLanguageProvider>
  )
}
