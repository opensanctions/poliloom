'use client'

import { useState, Fragment } from 'react'
import { TwoPanel } from '@/components/layout/TwoPanel'
import { Button } from '@/components/ui/Button'
import { CenteredCard } from '@/components/ui/CenteredCard'
import { HeaderedBox } from '@/components/ui/HeaderedBox'
import {
  EvaluationView,
  FooterContext,
  SourceSelection,
  findInitialSelection,
} from '@/components/evaluation/EvaluationView'
import { PoliticianHeader } from '@/components/evaluation/PoliticianHeader'
import { SourceViewer } from '@/components/evaluation/SourceViewer'
import { GroupTitle } from '@/components/evaluation/GroupTitle'
import { StatementItemView } from '@/components/evaluation/StatementItemView'
import { SourcesSection } from '@/components/evaluation/SourcesSection'
import { TutorialActions } from './_components/TutorialActions'
import { TutorialFooter } from './_components/TutorialFooter'
import { SuccessFeedback } from './_components/SuccessFeedback'
import { ErrorFeedback } from './_components/ErrorFeedback'
import { useSettings } from '@/contexts/SettingsContext'
import { useClaimPolitician } from '@/hooks/useClaimPolitician'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_label } from '@/lib/labels'
import type { ReviewSubmitPayload } from '@/types'
import { groupStatementsIntoSections, statementItemKey } from '@/lib/actions'
import {
  TutorialStep,
  TutorialReviewStep,
  tutorialReviewSteps,
  tutorialSources,
  extractedDataPolitician,
} from './tutorialData'
export { TutorialStep }

interface CheckResult {
  isCorrect: boolean
  mistakes: string[]
}

/** Validate the submitted decisions against the expected ones for the step. */
function checkStep(payload: ReviewSubmitPayload, stepData: TutorialReviewStep): CheckResult {
  const mistakes: string[] = []

  for (const action of stepData.politician.actions) {
    const expected = stepData.expectedDecisions[action.id]
    if (expected === undefined) continue
    const decision = payload.actions.find((a) => a.id === action.id)?.is_accepted ?? null
    if (decision !== expected) mistakes.push(action.id)
  }

  return { isCorrect: mistakes.length === 0, mistakes }
}

function TutorialReviewStepView({
  reviewStep,
  onSubmit,
  footer,
}: {
  reviewStep: TutorialReviewStep
  onSubmit: (payload: ReviewSubmitPayload) => Promise<void>
  footer: (context: FooterContext) => React.ReactNode
}) {
  const [selection, setSelection] = useState<SourceSelection | null>(() =>
    findInitialSelection(reviewStep.politician, []),
  )
  return (
    <EvaluationView
      politician={reviewStep.politician}
      selection={selection}
      onSelectionChange={setSelection}
      onSubmit={onSubmit}
      footer={footer}
      sourcesApiPath="/api/tutorial-pages"
    />
  )
}

// Step ranges
const BASIC_START = TutorialStep.Welcome
const BASIC_END = TutorialStep.BasicKeyTakeaways
const ADVANCED_START = TutorialStep.AdvancedWelcome
const ADVANCED_END = TutorialStep.AdvancedKeyTakeaways

export interface TutorialContentProps {
  initialStep?: TutorialStep // For testing - allows starting at any step
}

export function TutorialContent({ initialStep }: TutorialContentProps) {
  const { settings, patch } = useSettings()
  const hasCompletedBasicTutorial = settings?.basic_tutorial_completed ?? true
  const hasCompletedAdvancedTutorial = settings?.advanced_tutorial_completed ?? true
  const isAdvancedMode = settings?.advanced_mode ?? false
  const { claimAndNavigate: startReview, isClaiming } = useClaimPolitician()
  const labelLanguages = useLabelLanguages()

  const getStartingStep = (): TutorialStep => {
    if (initialStep !== undefined) return initialStep
    if (!hasCompletedBasicTutorial) return BASIC_START
    if (isAdvancedMode && !hasCompletedAdvancedTutorial) return ADVANCED_START
    return BASIC_START
  }

  const [step, setStep] = useState(getStartingStep)

  const [checkResult, setCheckResult] = useState<CheckResult | null>(null)

  const advance = () => {
    const nextStep = step + 1
    if (nextStep > BASIC_END && !hasCompletedBasicTutorial) {
      patch({ basic_tutorial_completed: true })
    }
    if (nextStep > ADVANCED_END && !hasCompletedAdvancedTutorial) {
      patch({ advanced_tutorial_completed: true })
    }
    setCheckResult(null)
    setStep(nextStep)
  }

  const isBasicComplete = step > BASIC_END
  const isAdvancedComplete = step > ADVANCED_END
  const shouldShowAdvanced = isAdvancedMode && !hasCompletedAdvancedTutorial
  const isComplete = (isBasicComplete && !shouldShowAdvanced) || isAdvancedComplete

  if (isComplete) {
    return (
      <CenteredCard emoji="🎉" title="Tutorial Complete!">
        <p className="mb-8">
          You&apos;re all set! You now have everything you need to start reviewing politician data.
        </p>
        <Button onClick={startReview} size="large" fullWidth disabled={isClaiming}>
          Start Reviewing
        </Button>
      </CenteredCard>
    )
  }

  if (step === TutorialStep.Welcome) {
    return (
      <CenteredCard emoji="👋" title="Welcome to PoliLoom!">
        <p className="mb-8">
          Help improve open political data by reviewing proposed changes to Wikidata.
        </p>
        <TutorialActions onSkip={startReview} buttonText="Let's Go" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.WhyYourHelpMatters) {
    return (
      <CenteredCard emoji="🤖" title="Why Your Help Matters">
        <div className="mb-8 space-y-4">
          <p>
            We&apos;ll show you a politician, what Wikidata already says, and changes the AI
            proposed based on source documents.
          </p>
          <p>
            <strong>Would you make this change on Wikidata?</strong> Use the quotes and sources to
            judge whether you&apos;re confident enough to make it. You don&apos;t need to
            independently verify every extraction or source.
          </p>
        </div>
        <TutorialActions onSkip={startReview} buttonText="Got It" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.SourceDocuments) {
    return (
      <TwoPanel
        left={
          <CenteredCard emoji="📄" title="Source Documents">
            <div className="mb-8 space-y-4">
              <p>
                On the right you&apos;ll see archived web pages from government portals, Wikipedia,
                and other official sources.
              </p>
              <p>We save copies so you can check the context even if the original page changes.</p>
            </div>
            <TutorialActions onSkip={startReview} buttonText="Next" onNext={advance} />
          </CenteredCard>
        }
        right={<SourceViewer pageId="tutorial-page-1" apiBasePath="/api/tutorial-pages" />}
      />
    )
  }

  if (step === TutorialStep.LinkedSources) {
    return (
      <TwoPanel
        left={
          <div className="overflow-y-auto p-6 h-full flex flex-col gap-8">
            <PoliticianHeader
              name={best_label(
                extractedDataPolitician.terms,
                labelLanguages,
                extractedDataPolitician.wikidata_id ?? extractedDataPolitician.id,
              )}
              wikidataId={extractedDataPolitician.wikidata_id ?? undefined}
            />
            <SourcesSection
              sources={[tutorialSources.page1]}
              activeSourceId={null}
              onViewSource={() => {}}
            />
          </div>
        }
        right={
          <CenteredCard emoji="🔗" title="Linked Sources">
            <div className="mb-8 space-y-4">
              <p>
                On the left you&apos;ll see what sources we have for each politician. We find and
                archive these automatically.
              </p>
              <p>
                Each proposal shows the sources it draws on, so you can see where the suggested
                change came from.
              </p>
            </div>
            <TutorialActions onSkip={startReview} buttonText="Next" onNext={advance} />
          </CenteredCard>
        }
      />
    )
  }

  if (step === TutorialStep.ExtractedData) {
    const sections = groupStatementsIntoSections(
      extractedDataPolitician.statements,
      extractedDataPolitician.actions,
    )
    return (
      <TwoPanel
        left={
          <div className="overflow-y-auto p-6 h-full flex flex-col gap-8">
            <PoliticianHeader
              name={best_label(
                extractedDataPolitician.terms,
                labelLanguages,
                extractedDataPolitician.wikidata_id ?? extractedDataPolitician.id,
              )}
              wikidataId={extractedDataPolitician.wikidata_id ?? undefined}
            />
            <SourcesSection
              sources={extractedDataPolitician.sources}
              activeSourceId={null}
              onViewSource={() => {}}
            />
            {sections.map((section) => (
              <div key={section.title}>
                <h2 className="text-xl font-semibold text-foreground mb-4">{section.title}</h2>
                <div className="space-y-4">
                  {section.groups.map((group) => {
                    const first = group.items[0]
                    const terms =
                      first.statement?.entity_terms ?? first.proposals[0]?.[0]?.entity_terms ?? null
                    const isNewGroup =
                      section.sectionType !== 'date' &&
                      group.items.every(
                        (item) => item.statement === null && item.proposals[0][0].change === 'add',
                      )
                    return (
                      <HeaderedBox
                        key={group.key}
                        title={
                          <GroupTitle
                            sectionType={section.sectionType}
                            groupKey={group.key}
                            terms={terms}
                            proposed={isNewGroup}
                          />
                        }
                      >
                        <div className="space-y-3">
                          {group.items.map((item, index) => (
                            <Fragment key={statementItemKey(item)}>
                              {index > 0 && <hr className="border-border-muted my-3" />}
                              <StatementItemView
                                item={item}
                                isNewGroup={isNewGroup}
                                decisions={{}}
                                onDecision={() => {}}
                                onViewSource={() => {}}
                                activeSourceId={null}
                              />
                            </Fragment>
                          ))}
                        </div>
                      </HeaderedBox>
                    )
                  })}
                </div>
              </div>
            ))}
          </div>
        }
        right={
          <CenteredCard emoji="🗂️" title="Statements & Proposals">
            <div className="mb-8 space-y-4">
              <p>
                Below the sources you&apos;ll see what Wikidata already states about the politician,
                and the changes the AI proposed from the documents.
              </p>
              <p>
                Quotes and links to the full sources help you judge a proposal. You make one
                decision about the change itself, even if several sources suggest it or more sources
                turn up.
              </p>
            </div>
            <TutorialActions onSkip={startReview} buttonText="Next" onNext={advance} />
          </CenteredCard>
        }
      />
    )
  }

  if (step === TutorialStep.GiveItATry) {
    return (
      <CenteredCard emoji="🎯" title="Give It a Try">
        <p className="mb-8">
          Would you add either of these birth dates to Wikidata? Check the quotes to see who each
          date is about. Accept the change you&apos;d make and discard the one you&apos;re confident
          is wrong.
        </p>
        <TutorialActions onSkip={startReview} buttonText="Let's do it" onNext={advance} />
      </CenteredCard>
    )
  }

  // Interactive review steps — all share the same structure
  const reviewStep = tutorialReviewSteps[step]
  if (reviewStep) {
    if (checkResult?.isCorrect) {
      return (
        <SuccessFeedback
          title={reviewStep.success.title}
          message={reviewStep.success.message}
          onNext={advance}
          onSkip={startReview}
        />
      )
    }
    if (checkResult) {
      return (
        <ErrorFeedback
          title={reviewStep.error.title}
          message={reviewStep.error.message}
          hint={reviewStep.error.hint}
          onRetry={() => setCheckResult(null)}
          onSkip={startReview}
        />
      )
    }
    return (
      <TutorialReviewStepView
        key={reviewStep.politician.id}
        reviewStep={reviewStep}
        onSubmit={async (payload) => setCheckResult(checkStep(payload, reviewStep))}
        footer={({ decidedCount, submit }) => (
          <TutorialFooter
            onSkip={startReview}
            isComplete={decidedCount === reviewStep.politician.actions.length}
            onSubmit={submit}
            onBack={() => setStep(reviewStep.backStep)}
          />
        )}
      />
    )
  }

  if (step === TutorialStep.MultipleSources) {
    return (
      <CenteredCard emoji="📚" title="Multiple Sources">
        <p className="mb-8">
          Different proposals can draw on different sources. In this exercise, use
          &ldquo;View&rdquo; to switch between sources as you decide whether to add each position to
          Wikidata.
        </p>
        <TutorialActions onSkip={startReview} buttonText="Let's do it" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.SpecificOverGeneric) {
    return (
      <CenteredCard emoji="🎯" title="Specific Over Generic">
        <p className="mb-8">
          A proposal can be accurate and still add nothing to Wikidata. If the same information is
          already there in a more specific statement, discard the generic proposal.
        </p>
        <TutorialActions onSkip={startReview} buttonText="Let's do it" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.BasicKeyTakeaways) {
    return (
      <CenteredCard emoji="💡" title="Key Takeaways">
        <div className="mb-8 space-y-4">
          <p>
            Accept a proposal if you&apos;re confident you&apos;d make that change on Wikidata.
            Discard it if you&apos;re confident it shouldn&apos;t be made: discarding removes the
            proposal from review for everyone.
          </p>
          <p>
            If you&apos;re unsure, leave the proposal undecided. That skips it without discarding
            it, so someone else can review it.
          </p>
        </div>
        <TutorialActions onSkip={startReview} buttonText="Got It!" onNext={advance} />
      </CenteredCard>
    )
  }

  // ============ ADVANCED TUTORIAL STEPS ============
  if (step === TutorialStep.AdvancedWelcome) {
    return (
      <CenteredCard emoji="⚡" title="Advanced Mode Tutorial">
        <div className="mb-8 space-y-4">
          <p>
            Welcome to advanced mode! Here you&apos;ll also review proposed edits to statements
            Wikidata already has.
          </p>
          <p>
            Edits can make a value more precise, complete a missing timeframe, or add a reference.
            Ask the same question as before: would you make this change on Wikidata?
          </p>
        </div>
        <TutorialActions onSkip={startReview} buttonText="Let's Advance" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.RefiningValues) {
    return (
      <CenteredCard emoji="🎯" title="Refining Values">
        <p className="mb-8">
          Sometimes a source pins down a value more precisely than Wikidata does — a full birth date
          instead of just a year. Use the quote to decide whether you&apos;d make that refinement.
        </p>
        <TutorialActions onSkip={startReview} buttonText="Let's do it" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.CompletingTimeframes) {
    return (
      <CenteredCard emoji="📅" title="Completing Timeframes">
        <div className="mb-8 space-y-4">
          <p>
            Political positions can gain a missing start date — or carry a wrong one. Proposed edits
            show you exactly what would change.
          </p>
          <p>Use the quotes to judge whether the dates apply to the position being edited.</p>
        </div>
        <TutorialActions onSkip={startReview} buttonText="Let's do it" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.AddingReferences) {
    return (
      <CenteredCard emoji="📚" title="Adding References">
        <div className="mb-8 space-y-4">
          <p>
            <strong>Would you add this reference to this Wikidata statement?</strong> The change is
            to the references, not to the statement itself.
          </p>
          <p>
            Use the quote and its context to decide whether the source supports the statement. Even
            if you know the fact is true, this source might not be a good reference for it.
          </p>
        </div>
        <TutorialActions onSkip={startReview} buttonText="Let's do it" onNext={advance} />
      </CenteredCard>
    )
  }

  if (step === TutorialStep.AdvancedKeyTakeaways) {
    return (
      <CenteredCard emoji="💡" title="Key Takeaways">
        <div className="mb-8 space-y-4">
          <p>
            Whether you&apos;re refining a date or adding a reference, use the evidence to decide if
            you&apos;re confident you&apos;d make that edit on Wikidata.
          </p>
          <p>
            Discarding removes the proposal from review for everyone. If you&apos;re unsure, skip it
            by leaving it undecided.
          </p>
        </div>
        <TutorialActions onSkip={startReview} buttonText="Got It!" onNext={advance} />
      </CenteredCard>
    )
  }
}
