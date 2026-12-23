'use client'

import { useState, useTransition } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { ContentPage } from '@/components/layout/Page'
import { useFilters } from '@/contexts/FilterContext'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { CountryFilter, LanguageEditor } from './ReviewPreferences'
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
    <ContentPage
      emoji={tutorialCompleted ? '📖' : '👋'}
      title={tutorialCompleted ? 'Ready to review?' : 'Let’s get you started'}
      description={
        tutorialCompleted
          ? 'Help improve Wikidata, one source at a time.'
          : 'Help improve information about politicians from around the world on Wikidata.'
      }
    >
      <Card>
        <div>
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
                <h2 className="text-sm text-foreground-muted">Languages you can read</h2>
                <p className="mt-1 text-lg font-semibold wrap-anywhere">
                  {new Intl.ListFormat('en').format(
                    languageQids.map((qid) => languages.find((l) => l.qid === qid)?.label ?? qid),
                  )}
                </p>
              </div>
              <Button
                variant="secondary"
                size="small"
                aria-label="Edit languages"
                onClick={() => setEditing(true)}
              >
                Edit
              </Button>
            </div>
          )}
        </div>
        <CountryFilter countries={countries} selected={countryQids} onChange={changeCountries} />
      </Card>

      {!choosingLanguages &&
        (!tutorialCompleted ? (
          <Button href="/tutorial" size="large">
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
          >
            {isClaiming ? 'Finding a review…' : 'Start reviewing'}
          </Button>
        ))}
    </ContentPage>
  )
}
