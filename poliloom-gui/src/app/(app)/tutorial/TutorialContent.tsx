'use client'

import { useState } from 'react'
import { Page } from '@/components/layout/Page'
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
        <div className="flex flex-wrap justify-between items-center max-sm:text-sm max-sm:[&_button]:px-2">
          <Button variant="secondary" onClick={onSkip}>
            Skip Tutorial
          </Button>
          <div className="flex sm:gap-3 ms-auto">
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

type Step = 'welcome' | number | 'takeaways'

export function TutorialContent() {
  const { settings, patch } = useSettings()
  const { claimAndNavigate: startReview, isClaiming, redirectTo } = useClaimPolitician()
  const [step, setStep] = useState<Step>('welcome')
  const [phase, setPhase] = useState<'intro' | 'review' | 'error'>('intro')

  const finishTutorial = () => {
    if (settings?.tutorial_completed === false) void patch({ tutorial_completed: true })
    void startReview()
  }

  if (typeof step === 'number' && phase === 'review') {
    return (
      <ReviewExercise
        exercise={exercises[step]}
        onCheck={(correct) => {
          if (!correct) return setPhase('error')
          setPhase('intro')
          setStep(step + 1 < exercises.length ? step + 1 : 'takeaways')
        }}
        onBack={() => setPhase('intro')}
        onSkip={finishTutorial}
      />
    )
  }

  if (step === 'welcome') {
    return (
      <Page>
        <CenteredCard emoji="👋" title="Welcome to PoliLoom!">
          <div className="mb-8 space-y-4">
            <p>
              PoliLoom uses AI to find information about politicians in online sources and suggest
              improvements to Wikidata.
            </p>
            <p>AI can make mistakes. That&apos;s where you come in.</p>
            <p>For each suggestion, ask yourself:</p>
            <p>
              <strong>Would I make this change on Wikidata?</strong>
            </p>
          </div>
          <TutorialActions
            onSkip={finishTutorial}
            buttonText="Let's Go"
            onNext={() => setStep(0)}
          />
        </CenteredCard>
      </Page>
    )
  }

  if (typeof step === 'number') {
    const exercise = exercises[step]
    const review = () => setPhase('review')
    if (phase === 'intro') {
      return (
        <Page>
          <CenteredCard emoji={exercise.emoji} title={exercise.title}>
            <div className="mb-8 space-y-4">
              <p>{exercise.intro}</p>
              <p>{exercise.instruction}</p>
              {step === 0 && <p>Nothing you do in this tutorial will be submitted to Wikidata.</p>}
            </div>
            <TutorialActions onSkip={finishTutorial} buttonText="Let's do it" onNext={review} />
          </CenteredCard>
        </Page>
      )
    }
    return (
      <Page>
        <CenteredCard emoji="🤔" title="Not Quite Right">
          <p className="mb-4">{exercise.instruction}</p>
          <p className="mb-8 text-accent-foreground font-medium">{exercise.hint}</p>
          <TutorialActions buttonText="Try Again" onNext={review} onSkip={finishTutorial} />
        </CenteredCard>
      </Page>
    )
  }

  return (
    <Page>
      <CenteredCard emoji="💡" title="A Few Things to Remember">
        <div className="mb-8 space-y-4">
          <p>
            Well done! Jane’s biography confirms her birthplace. Serving on the Education Committee
            doesn’t make her the Minister of Education.
          </p>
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
        </div>
        <Button onClick={finishTutorial} size="large" fullWidth disabled={isClaiming}>
          {redirectTo === '/setup' ? 'Check Wikidata access' : 'Start Reviewing'}
        </Button>
      </CenteredCard>
    </Page>
  )
}
