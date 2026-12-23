'use client'

import { useTransition } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { Box } from '@/components/ui/Box'
import { Button } from '@/components/ui/Button'
import { ContentPage } from '@/components/layout/Page'
import { MultiSelect, MultiSelectOption } from '@/components/entity/MultiSelect'
import { useFilters } from '@/contexts/FilterContext'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { CountryResponse, LanguageResponse } from '@/types'
import { best_label } from '@/lib/labels'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'

interface HomeContentProps {
  languages: LanguageResponse[]
  countries: CountryResponse[]
  tutorialCompleted: boolean
}

export function HomeContent({ languages, countries, tutorialCompleted }: HomeContentProps) {
  const router = useRouter()
  const emptyResult = useSearchParams().get('empty') === '1'
  const { languageQids, countryQids, setLanguages, setCountries } = useFilters()
  const { claimAndNavigate } = useClaimPolitician()
  const [isClaiming, startTransition] = useTransition()
  const labelLanguages = useLabelLanguages()

  const changeFilters = (setFilters: (qids: string[]) => void) => (qids: string[]) => {
    if (emptyResult) router.replace('/')
    setFilters(qids)
  }

  const languageOptions: MultiSelectOption[] = languages.map((lang) => ({
    value: lang.wikidata_id,
    label: best_label(lang.terms, labelLanguages, lang.wikidata_id),
    count: lang.sources_count,
  }))

  const countryOptions: MultiSelectOption[] = countries.map((country) => ({
    value: country.wikidata_id,
    label: best_label(country.terms, labelLanguages, country.wikidata_id),
    count: country.citizenships_count,
  }))

  return (
    <ContentPage>
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-foreground mb-4">Configure Your Session</h1>
        <p className="text-lg text-foreground-tertiary">
          Pick your focus, then work through politicians at your own pace.
        </p>
      </div>

      <div className="space-y-6">
        <MultiSelect
          title="Which countries are you interested in?"
          description="We'll show you politicians with citizenship from these countries"
          icon="🌍"
          options={countryOptions}
          selected={countryQids}
          onChange={changeFilters(setCountries)}
        />

        <MultiSelect
          title="What languages can you read?"
          description="We'll show you politicians with source documents in these languages"
          icon="🌐"
          options={languageOptions}
          selected={languageQids}
          onChange={changeFilters(setLanguages)}
          minimumSelections={1}
        />
      </div>

      {/* CTA Section */}
      <Box className="mt-6 p-4 sm:mt-12 sm:p-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-lg font-semibold text-foreground mb-2">
              {emptyResult ? 'No politicians found' : 'Ready to start?'}
            </h3>
            <p className="text-foreground-tertiary">
              {emptyResult
                ? 'No politicians found for your current filters. Try different filters to continue contributing.'
                : 'Your filters are set. Begin reviewing politicians that match your criteria.'}
            </p>
          </div>
          {!tutorialCompleted ? (
            <Button href="/tutorial" size="xlarge" className="shrink-0">
              Start Tutorial
            </Button>
          ) : (
            <Button
              onClick={() => startTransition(claimAndNavigate)}
              disabled={emptyResult || isClaiming}
              size="xlarge"
              className="shrink-0"
            >
              Start Your Session
            </Button>
          )}
        </div>
      </Box>
    </ContentPage>
  )
}
