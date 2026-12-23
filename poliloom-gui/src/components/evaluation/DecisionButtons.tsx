interface DecisionButtonsProps {
  decision: boolean | undefined
  onDecision: (accepted: boolean) => void
  describedBy: string
}

export function DecisionButtons({ decision, onDecision, describedBy }: DecisionButtonsProps) {
  return (
    <div className="flex flex-wrap justify-end gap-2">
      <button
        className="button button-small bg-success/10 text-success hover:bg-success/15 aria-pressed:bg-success aria-pressed:text-surface"
        aria-pressed={decision === true}
        aria-describedby={describedBy}
        onClick={() => onDecision(true)}
        title="Approve this change for submission to Wikidata"
      >
        {decision === true ? '✓ Accepted' : '✓ Accept'}
      </button>
      <button
        className="button button-small bg-danger/10 text-danger hover:bg-danger/15 aria-pressed:bg-danger aria-pressed:text-surface"
        aria-pressed={decision === false}
        aria-describedby={describedBy}
        onClick={() => onDecision(false)}
        title="On submission, remove this proposal from review for everyone"
      >
        {decision === false ? '× Discarded' : '× Discard'}
      </button>
    </div>
  )
}
