'use client'

import { useState, useTransition, type ReactNode } from 'react'
import { Page, PageActions, PageContent } from '@/components/layout/Page'
import { EvaluationView } from '@/components/evaluation/EvaluationView'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { exercises, type Exercise } from './tutorialData'

function ReviewExercise({
  exercise,
  onCheck,
  onBack,
  onSkip,
}: {
  exercise: Exercise
  onCheck: (correct: boolean) => void
  onBack: () => void
  onSkip?: () => void
}) {
  const { politician, answers } = exercise
  const { actions } = politician

  return (
    <EvaluationView
      politician={politician}
      title="Jane Doe"
      sourceUrl={(id) => `/tutorial/${id}.html`}
      footer={(decisions) => (
        <div className="flex flex-wrap justify-between items-center max-sm:text-sm">
          <button className="button button-quiet max-sm:px-2" onClick={onSkip} disabled={!onSkip}>
            Skip tutorial
          </button>
          <div className="flex sm:gap-3 ms-auto">
            <button className="button button-quiet button-large max-sm:px-2" onClick={onBack}>
              Go back
            </button>
            <button
              className="button button-primary button-large max-sm:px-2"
              onClick={() =>
                onCheck(actions.every(({ id, group_key }) => decisions[group_key] === answers[id]))
              }
              disabled={actions.some(({ group_key }) => decisions[group_key] === undefined)}
            >
              Check answers
            </button>
          </div>
        </div>
      )}
    />
  )
}

type Step =
  | 'welcome'
  | 'takeaways'
  | {
      index: number
      phase: 'intro' | 'review' | 'success' | 'error'
    }

export function TutorialContent({ tutorialCompleted }: { tutorialCompleted: boolean }) {
  const { claimAndNavigate, redirectTo } = useClaimPolitician()
  const [pending, startTransition] = useTransition()
  const [step, setStep] = useState<Step>('welcome')

  function finishTutorial() {
    startTransition(async () => {
      if (!tutorialCompleted) {
        try {
          const response = await fetch('/api/settings', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tutorial_completed: true }),
          })
          if (!response.ok) throw new Error(`PATCH /api/settings: ${response.status}`)
        } catch (error) {
          console.warn('Could not save tutorial completion', error)
        }
      }
      await claimAndNavigate()
    })
  }

  function actions(label: string, onNext: () => void) {
    return (
      <PageActions>
        {step !== 'takeaways' && (
          <button
            className="button button-quiet button-large"
            onClick={finishTutorial}
            disabled={pending}
          >
            Skip tutorial
          </button>
        )}
        <button className="button button-primary button-large" onClick={onNext} disabled={pending}>
          {label}
        </button>
      </PageActions>
    )
  }

  let message: ReactNode
  if (step === 'welcome') {
    message = (
      <PageContent emoji="👋" title="Welcome to PoliLoom!">
        <p>
          PoliLoom uses AI to find information about politicians in online sources and suggest
          improvements to Wikidata.
        </p>
        <p>AI can make mistakes. That&apos;s where you come in.</p>
        <p>For each suggestion, ask yourself:</p>
        <p>
          <strong>Would I make this change on Wikidata?</strong>
        </p>
        {actions("Let's go", () => setStep({ index: 0, phase: 'intro' }))}
      </PageContent>
    )
  } else if (step === 'takeaways') {
    const needsSetup = redirectTo === '/setup'
    message = (
      <PageContent emoji="💡" title="A few things to remember">
        <p>
          <strong>Accept</strong> a change if you’re confident you’d make it on Wikidata. Accepted
          changes are submitted using your Wikidata account.
        </p>
        <p>
          <strong>Discard</strong> a change if you’re confident it shouldn’t be made. This removes
          the suggestion from review for everyone.
        </p>
        <p>
          <strong>Not sure?</strong> Leave it undecided so someone else can review it later.
        </p>
        {needsSetup && (
          <p>
            Before you start reviewing, check whether PoliLoom can publish edits through your
            Wikidata account.
          </p>
        )}
        {actions(needsSetup ? 'Check Wikidata access' : 'Start reviewing', finishTutorial)}
      </PageContent>
    )
  } else {
    const { index, phase } = step
    const exercise = exercises[index]
    const review = () => setStep({ index, phase: 'review' })
    if (phase === 'review') {
      return (
        <ReviewExercise
          exercise={exercise}
          onCheck={(correct) => setStep({ index, phase: correct ? 'success' : 'error' })}
          onBack={() => setStep({ index, phase: 'intro' })}
          onSkip={pending ? undefined : finishTutorial}
        />
      )
    }

    if (phase === 'intro') {
      message = (
        <PageContent emoji={exercise.emoji} title={exercise.title}>
          <p>{exercise.intro}</p>
          <p>{exercise.instruction}</p>
          {index === 0 && <p>Nothing you do in this tutorial will be submitted to Wikidata.</p>}
          {actions("Let's do it", review)}
        </PageContent>
      )
    } else if (phase === 'success') {
      const advance = () =>
        setStep(index + 1 < exercises.length ? { index: index + 1, phase: 'intro' } : 'takeaways')
      message = (
        <PageContent emoji="🎉" title={exercise.successTitle}>
          <p>{exercise.explanation}</p>
          <p>{exercise.lesson}</p>
          {actions('Continue', advance)}
        </PageContent>
      )
    } else {
      message = (
        <PageContent emoji="🤔" title="Not quite right">
          <p>{exercise.instruction}</p>
          <p className="text-accent-foreground font-medium">{exercise.hint}</p>
          {actions('Try again', review)}
        </PageContent>
      )
    }
  }
  return <Page>{message}</Page>
}
