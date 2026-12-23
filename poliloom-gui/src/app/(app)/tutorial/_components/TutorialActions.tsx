import { Button } from '@/components/ui/Button'

interface TutorialActionsProps {
  buttonText: string
  onNext: () => void
  onSkip?: () => void
}

export function TutorialActions({ buttonText, onNext, onSkip }: TutorialActionsProps) {
  return (
    <>
      <Button onClick={onNext} size="large">
        {buttonText}
      </Button>
      <Button onClick={onSkip} disabled={!onSkip} variant="quiet" size="large">
        Skip tutorial
      </Button>
    </>
  )
}
