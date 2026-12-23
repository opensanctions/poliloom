import { Button } from '@/components/ui/Button'

interface TutorialActionsProps {
  buttonText: string
  onNext: () => void
  onSkip?: () => void
}

export function TutorialActions({ buttonText, onNext, onSkip }: TutorialActionsProps) {
  return (
    <div className="flex flex-col gap-4">
      <Button onClick={onNext} size="large" fullWidth>
        {buttonText}
      </Button>
      <Button onClick={onSkip} disabled={!onSkip} variant="secondary" size="large" fullWidth>
        Skip Tutorial
      </Button>
    </div>
  )
}
