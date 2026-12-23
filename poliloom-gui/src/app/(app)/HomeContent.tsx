'use client'

import { useState, useTransition } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { Box } from '@/components/ui/Box'
import { Button } from '@/components/ui/Button'
import { ContentPage } from '@/components/layout/Page'
import { useFilters } from '@/contexts/FilterContext'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { CountryFilter, LanguageEditor, type Option } from './ReviewPreferences'

interface HomeContentProps {
  languages: Option[]
  suggestions: string[]
  countries: Option[]
  tutorialCompleted: boolean
}

export function HomeContent({
  languages,
  suggestions,
  countries,
  tutorialCompleted,
}: HomeContentProps) {
  const router = useRouter()
  const emptyResult = useSearchParams().get('empty') === '1'
  const { languageQids, countryQids, setCountries } = useFilters()
  const { claimAndNavigate } = useClaimPolitician()
  const [isClaiming, startTransition] = useTransition()
  const [editing, setEditing] = useState(false)
  const choosingLanguages = !languageQids || editing

  function clearEmptyResult() {
    if (emptyResult) router.replace('/')
  }

  function changeCountries(qids: string[]) {
    setCountries(qids)
    clearEmptyResult()
  }

  return (
    <ContentPage>
      <div className="mx-auto max-w-xl space-y-6 sm:pt-6">
        <header>
          <h1 className="text-3xl font-bold tracking-tight text-foreground">
            {tutorialCompleted ? 'Review sources' : 'Get started'}
          </h1>
          <p className="mt-2 text-foreground-tertiary">
            Check facts about politicians before they go on Wikidata.
          </p>
        </header>

        <Box className="divide-y divide-border">
          <section className="p-4 sm:p-6">
            {choosingLanguages ? (
              <LanguageEditor
                languages={languages}
                initial={languageQids ?? suggestions}
                onCancel={languageQids ? () => setEditing(false) : undefined}
                onSaved={() => {
                  setEditing(false)
                  clearEmptyResult()
                  router.refresh()
                }}
              />
            ) : (
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h2 className="font-semibold text-foreground">Languages you can read</h2>
                  <p className="mt-1 wrap-anywhere text-foreground-secondary">
                    {languageQids
                      .map((qid) => languages.find((l) => l.qid === qid)?.label ?? qid)
                      .join(', ')}
                  </p>
                </div>
                <Button
                  variant="info"
                  size="small"
                  aria-label="Edit languages"
                  onClick={() => setEditing(true)}
                >
                  Edit
                </Button>
              </div>
            )}
          </section>
          <CountryFilter countries={countries} selected={countryQids} onChange={changeCountries} />
        </Box>

        {!choosingLanguages &&
          (!tutorialCompleted ? (
            <Button href="/tutorial" size="large" fullWidth>
              Start tutorial
            </Button>
          ) : emptyResult ? (
            <p role="status" className="text-center text-foreground-secondary">
              {countryQids.length > 0 ? (
                <>
                  No reviews available for the selected countries right now.{' '}
                  <button
                    className="cursor-pointer text-accent-foreground underline"
                    onClick={() => changeCountries([])}
                  >
                    Show all countries
                  </button>
                </>
              ) : (
                'You’re all caught up! No reviews are available in your languages right now.'
              )}
            </p>
          ) : (
            <Button
              onClick={() => startTransition(claimAndNavigate)}
              disabled={isClaiming}
              size="large"
              fullWidth
            >
              {isClaiming ? 'Finding a review…' : 'Start reviewing'}
            </Button>
          ))}
      </div>
    </ContentPage>
  )
}
