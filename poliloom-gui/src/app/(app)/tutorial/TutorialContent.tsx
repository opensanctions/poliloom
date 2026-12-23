'use client'

import { useState, useTransition, type ReactNode } from 'react'
import { Page, PageActions, PageContent } from '@/components/layout/Page'
import { EvaluationView } from '@/components/evaluation/EvaluationView'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import type { Action } from '@/types'
import { exercises, type Exercise } from './tutorialData'

function ReviewExercise({
  exercise,
  onCheck,
  onBack,
  onSkip,
}: {
  exercise: Exercise
  onCheck: (mistake: Action | undefined) => void
  onBack: () => void
  onSkip?: () => void
}) {
  const { politician, answers } = exercise
  const { actions } = politician

  return (
    <EvaluationView
      politician={politician}
      title={<h1>Jane Doe</h1>}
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
                onCheck(
                  actions.find(({ id, group_key }) => decisions[group_key] !== answers[id].accept),
                )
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
  | { index: number; phase: 'intro' | 'review' | 'success' }
  | { index: number; phase: 'error'; mistake: Action }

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
          PoliLoom uses AI to suggest Wikidata edits about politicians. Compare each suggestion with
          the quoted source.
        </p>
        <h2>Would I make this change on Wikidata?</h2>
        <p>
          <strong>✓ Accept</strong> if you would.
        </p>
        <p>
          <strong>× Discard</strong> if you wouldn’t.
        </p>
        <p>
          <strong>Not sure?</strong> Leave it undecided.
        </p>
        {actions("Let's go", () => setStep({ index: 0, phase: 'intro' }))}
      </PageContent>
    )
  } else if (step === 'takeaways') {
    const needsSetup = redirectTo === '/setup'
    message = (
      <PageContent emoji="💡" title="A few things to remember">
        <p>In a real review, you don’t have to decide on every suggestion.</p>
        <p>
          ✓ <strong>Accept</strong> submits the edit through your Wikidata account.
        </p>
        <p>
          × <strong>Discard</strong> removes the suggestion for everyone.
        </p>
        <p>
          <strong>Not sure?</strong> Leave it for another reviewer.
        </p>
        {needsSetup && <p>Check that PoliLoom can publish edits through your Wikidata account.</p>}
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
          onCheck={(mistake) =>
            setStep(mistake ? { index, phase: 'error', mistake } : { index, phase: 'success' })
          }
          onBack={() => setStep({ index, phase: 'intro' })}
          onSkip={pending ? undefined : finishTutorial}
        />
      )
    }

    if (phase === 'intro') {
      message = (
        <PageContent emoji={exercise.emoji} title={exercise.title}>
          <p>{exercise.intro}</p>
          <h2>{exercise.question}</h2>
          <p>{exercise.instruction}</p>
          {index === 0 && <p>Practice edits won’t be submitted to Wikidata.</p>}
          {actions("Let's do it", review)}
        </PageContent>
      )
    } else if (step.phase === 'error') {
      const { mistake } = step
      message = (
        <PageContent emoji="🤔" title="Not quite right">
          <blockquote>“{mistake.evidence[0].passages[0].quotation}”</blockquote>
          <h2>{exercise.answers[mistake.id].hint}</h2>
          {actions('Try again', review)}
        </PageContent>
      )
    } else {
      const advance = () =>
        setStep(index + 1 < exercises.length ? { index: index + 1, phase: 'intro' } : 'takeaways')
      message = (
        <PageContent emoji="🎉" title={exercise.successTitle}>
          <p>{exercise.lesson}</p>
          {Object.entries(exercise.answers).map(([id, { accept, feedback }]) => (
            <p key={id}>
              <strong>{accept ? '✓ Accepted' : '× Discarded'}</strong> — {feedback}
            </p>
          ))}
          {actions('Continue', advance)}
        </PageContent>
      )
    }
  }
  return <Page>{message}</Page>
}
