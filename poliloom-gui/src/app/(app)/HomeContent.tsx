'use client'

import { useState, useTransition } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import Link from 'next/link'
import { Footer } from '@/components/layout/Footer'
import { Page, PageActions, PageContent } from '@/components/layout/Page'
import { useFilters } from '@/contexts/FilterContext'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { CountryFilter, LanguageEditor, LanguageSummary } from './ReviewPreferences'
import type { Option } from './SearchableChecklist'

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
    <Page>
      <PageContent
        emoji={tutorialCompleted ? '📖' : '👋'}
        title={tutorialCompleted ? 'Ready to review?' : 'Let’s get you started'}
      >
        <p>
          {tutorialCompleted
            ? 'Help improve Wikidata, one source at a time.'
            : 'Help improve information about politicians from around the world on Wikidata.'}
        </p>
        <section className="mt-6 sm:mt-8">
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
            <LanguageSummary
              languages={languages}
              selected={languageQids}
              onEdit={() => setEditing(true)}
            />
          )}
        </section>
        <div className="border-t border-border pt-4">
          <CountryFilter countries={countries} selected={countryQids} onChange={changeCountries} />
        </div>

        {!choosingLanguages && (
          <PageActions>
            {!tutorialCompleted ? (
              <Link className="button button-primary button-large" href="/tutorial">
                Start tutorial
              </Link>
            ) : emptyResult ? (
              <p role="status" className="grow text-foreground-secondary">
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
              <button
                className="button button-primary button-large"
                onClick={() => startTransition(claimAndNavigate)}
                disabled={isClaiming}
              >
                {isClaiming ? 'Finding a review…' : 'Start reviewing'}
              </button>
            )}
          </PageActions>
        )}
      </PageContent>
      <Footer />
    </Page>
  )
}
