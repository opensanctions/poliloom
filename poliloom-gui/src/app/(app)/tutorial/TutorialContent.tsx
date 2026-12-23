'use client'

import { useState, useTransition } from 'react'
import { Page } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { CenteredMessage } from '@/components/layout/CenteredMessage'
import { EvaluationView } from '@/components/evaluation/EvaluationView'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { TutorialActions } from './_components/TutorialActions'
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
        <div className="flex flex-wrap justify-between items-center max-sm:text-sm max-sm:[&_button]:px-2">
          <Button variant="quiet" onClick={onSkip} disabled={!onSkip}>
            Skip tutorial
          </Button>
          <div className="flex sm:gap-3 ms-auto">
            <Button onClick={onBack} variant="quiet" size="large">
              Go back
            </Button>
            <Button
              onClick={() =>
                onCheck(actions.every(({ id, group_key }) => decisions[group_key] === answers[id]))
              }
              disabled={actions.some(({ group_key }) => decisions[group_key] === undefined)}
              size="large"
            >
              Check answers
            </Button>
          </div>
        </div>
      )}
    />
  )
}

type Step = 'welcome' | number | 'takeaways'

export function TutorialContent({ tutorialCompleted }: { tutorialCompleted: boolean }) {
  const { claimAndNavigate, redirectTo } = useClaimPolitician()
  const [pending, startTransition] = useTransition()
  const [step, setStep] = useState<Step>('welcome')
  const [phase, setPhase] = useState<'intro' | 'review' | 'success' | 'error'>('intro')

  const onSkip = pending ? undefined : finishTutorial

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

  if (step === 'welcome') {
    return (
      <Page>
        <CenteredMessage
          emoji="👋"
          title="Welcome to PoliLoom!"
          actions={
            <TutorialActions onSkip={onSkip} buttonText="Let's go" onNext={() => setStep(0)} />
          }
        >
          <p>
            PoliLoom uses AI to find information about politicians in online sources and suggest
            improvements to Wikidata.
          </p>
          <p>AI can make mistakes. That&apos;s where you come in.</p>
          <p>For each suggestion, ask yourself:</p>
          <p>
            <strong>Would I make this change on Wikidata?</strong>
          </p>
        </CenteredMessage>
      </Page>
    )
  }

  if (typeof step === 'number') {
    const exercise = exercises[step]
    const review = () => setPhase('review')
    if (phase === 'intro') {
      return (
        <Page>
          <CenteredMessage
            emoji={exercise.emoji}
            title={exercise.title}
            actions={<TutorialActions onSkip={onSkip} buttonText="Let's do it" onNext={review} />}
          >
            <p>{exercise.intro}</p>
            <p>{exercise.instruction}</p>
            {step === 0 && <p>Nothing you do in this tutorial will be submitted to Wikidata.</p>}
          </CenteredMessage>
        </Page>
      )
    }
    if (phase === 'review') {
      return (
        <ReviewExercise
          exercise={exercise}
          onCheck={(correct) => setPhase(correct ? 'success' : 'error')}
          onBack={() => setPhase('intro')}
          onSkip={onSkip}
        />
      )
    }
    if (phase === 'success') {
      const advance = () => {
        setPhase('intro')
        setStep(step + 1 < exercises.length ? step + 1 : 'takeaways')
      }
      return (
        <Page>
          <CenteredMessage
            emoji="🎉"
            title={exercise.successTitle}
            actions={<TutorialActions buttonText="Continue" onNext={advance} onSkip={onSkip} />}
          >
            <p>{exercise.explanation}</p>
            <p>{exercise.lesson}</p>
          </CenteredMessage>
        </Page>
      )
    }
    return (
      <Page>
        <CenteredMessage
          emoji="🤔"
          title="Not quite right"
          actions={<TutorialActions buttonText="Try again" onNext={review} onSkip={onSkip} />}
        >
          <p>{exercise.instruction}</p>
          <p className="text-accent-foreground font-medium">{exercise.hint}</p>
        </CenteredMessage>
      </Page>
    )
  }

  return (
    <Page>
      <CenteredMessage
        emoji="💡"
        title="A few things to remember"
        actions={
          <Button onClick={finishTutorial} size="large" disabled={pending}>
            {redirectTo === '/setup' ? 'Check Wikidata access' : 'Start reviewing'}
          </Button>
        }
      >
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
        {redirectTo === '/setup' && (
          <p>
            Before you start reviewing, check whether PoliLoom can publish edits through your
            Wikidata account.
          </p>
        )}
      </CenteredMessage>
    </Page>
  )
}
