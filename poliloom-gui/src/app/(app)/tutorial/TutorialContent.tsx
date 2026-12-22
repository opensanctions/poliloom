'use client'

import { useState } from 'react'
import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { EvaluationView, useReview } from '@/components/evaluation/EvaluationView'
import { PoliticianHeader } from '@/components/evaluation/PoliticianHeader'
import { useSettings } from '@/contexts/SettingsContext'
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
  onSkip: () => void
}) {
  const { politician, answers } = exercise
  const review = useReview(politician, [])

  return (
    <EvaluationView
      review={review}
      header={<PoliticianHeader name="Jane Doe" />}
      sourceUrl={(id) => `/tutorial/${id}.html`}
      onSubmit={async ({ actions }) => {
        onCheck(actions.every(({ id, is_accepted }) => answers[id] === is_accepted))
      }}
      footer={({ decidedCount, submit }) => (
        <div className="flex justify-between items-center">
          <Button variant="secondary" onClick={onSkip}>
            Skip Tutorial
          </Button>
          <div className="flex gap-3">
            <Button onClick={onBack} variant="secondary" size="large">
              Go Back
            </Button>
            <Button
              onClick={submit}
              disabled={decidedCount !== politician.actions.length}
              size="large"
            >
              Check Answers
            </Button>
          </div>
        </div>
      )}
    />
  )
}

type Step = 'welcome' | 'how' | number | 'takeaways' | 'complete'

export function TutorialContent() {
  const { settings, patch } = useSettings()
  const { claimAndNavigate: startReview, isClaiming, restriction } = useClaimPolitician()
  const [step, setStep] = useState<Step>('welcome')
  const [phase, setPhase] = useState<'intro' | 'review' | 'success' | 'error'>('intro')

  const markCompleted = () => {
    if (settings?.tutorial_completed === false) void patch({ tutorial_completed: true })
  }
  const skipTutorial = () => {
    markCompleted()
    void startReview()
  }

  if (step === 'welcome') {
    return (
      <CenteredCard emoji="👋" title="Welcome to PoliLoom!">
        <div className="mb-8 space-y-4">
          <p>Help improve the world&apos;s knowledge about politicians.</p>
          <p>
            PoliLoom uses AI to find information about politicians in online sources and suggest
            improvements to Wikidata.
          </p>
          <p>
            <strong>Your job is to decide which changes are worth making.</strong>
          </p>
        </div>
        <TutorialActions
          onSkip={skipTutorial}
          buttonText="Let's Go"
          onNext={() => setStep('how')}
        />
      </CenteredCard>
    )
  }

  if (step === 'how') {
    return (
      <CenteredCard emoji="🤖" title="How It Works">
        <div className="mb-8 space-y-4">
          <p>AI can make mistakes. That&apos;s where you come in.</p>
          <p>
            For each politician, we&apos;ll show you what&apos;s already on Wikidata, the changes we
            suggest, and the sources behind them.
          </p>
          <p>Ask yourself one question:</p>
          <p>
            <strong>Would I make this change on Wikidata?</strong>
          </p>
        </div>
        <TutorialActions onSkip={skipTutorial} buttonText="Got It" onNext={() => setStep(0)} />
      </CenteredCard>
    )
  }

  if (typeof step === 'number') {
    const exercise = exercises[step]
    const review = () => setPhase('review')
    if (phase === 'intro') {
      return (
        <CenteredCard emoji={exercise.emoji} title={exercise.title}>
          <div className="mb-8 space-y-4">
            <p>{exercise.intro}</p>
            <p>{exercise.instruction}</p>
            {step === 0 && <p>Nothing you do in this tutorial will be submitted to Wikidata.</p>}
          </div>
          <TutorialActions onSkip={skipTutorial} buttonText="Let's do it" onNext={review} />
        </CenteredCard>
      )
    }
    if (phase === 'success') {
      return (
        <CenteredCard emoji="🎉" title={exercise.successTitle}>
          <p className="mb-8">{exercise.explanation}</p>
          <TutorialActions
            buttonText="Continue"
            onNext={() => {
              setPhase('intro')
              setStep(step + 1 < exercises.length ? step + 1 : 'takeaways')
            }}
            onSkip={skipTutorial}
          />
        </CenteredCard>
      )
    }
    if (phase === 'error') {
      return (
        <CenteredCard emoji="🤔" title="Not Quite Right">
          <p className="mb-4">{exercise.instruction}</p>
          <p className="mb-8 text-accent-foreground font-medium">{exercise.hint}</p>
          <TutorialActions buttonText="Try Again" onNext={review} onSkip={skipTutorial} />
        </CenteredCard>
      )
    }
    return (
      <ReviewExercise
        exercise={exercise}
        onCheck={(correct) => setPhase(correct ? 'success' : 'error')}
        onBack={() => setPhase('intro')}
        onSkip={skipTutorial}
      />
    )
  }

  if (step === 'takeaways') {
    const finish = () => {
      markCompleted()
      setStep('complete')
    }
    return (
      <CenteredCard emoji="💡" title="A Few Things to Remember">
        <div className="mb-8 space-y-4">
          <p>
            <strong>Accept</strong> a change if you&apos;re confident you&apos;d make it on
            Wikidata. Accepted changes are submitted using your Wikidata account.
          </p>
          <p>
            <strong>Discard</strong> a change if you&apos;re confident it shouldn&apos;t be made.
            This removes the suggestion from review for everyone.
          </p>
          <p>
            <strong>Not sure?</strong> Leave it undecided so someone else can review it later.
          </p>
          <p>You don&apos;t have to make a decision about every suggestion.</p>
        </div>
        <TutorialActions onSkip={skipTutorial} buttonText="Got It!" onNext={finish} />
      </CenteredCard>
    )
  }

  if (restriction) {
    return (
      <CenteredCard emoji="🎉" title="Tutorial complete!">
        <p className="mb-8">
          Before you start reviewing, check whether PoliLoom can publish edits through your Wikidata
          account.
        </p>
        <Button href="/setup" size="large" fullWidth>
          Check Wikidata access
        </Button>
      </CenteredCard>
    )
  }

  return (
    <CenteredCard emoji="🎉" title="You're Ready!">
      <p className="mb-8">
        You&apos;re all set to start improving Wikidata. Take your time, use your judgement, and
        remember that every contribution helps.
      </p>
      <Button onClick={startReview} size="large" fullWidth disabled={isClaiming}>
        Start Reviewing
      </Button>
    </CenteredCard>
  )
}
