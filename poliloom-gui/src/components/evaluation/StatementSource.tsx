import type { ActionEvidence, Passage } from '@/types'
import { SourceItem } from './SourceItem'

interface StatementSourceProps {
  evidence: ActionEvidence[]
  activeSourceId: string | null
  highlighted: Passage[]
  onViewSource: (sourceId: string) => void
}

export function StatementSource({
  evidence,
  activeSourceId,
  highlighted,
  onViewSource,
}: StatementSourceProps) {
  if (evidence.length === 0) {
    return null
  }

  return (
    <div className="space-y-2">
      {evidence
        .toSorted((a, b) => a.source.url.localeCompare(b.source.url))
        .map((ref) => (
          <SourceItem
            key={ref.source.id}
            page={ref.source}
            isActive={activeSourceId === ref.source.id}
            onView={() => onViewSource(ref.source.id)}
            label="View source"
          >
            {ref.passages.map(({ id, quotation }) => (
              <blockquote key={id} className="mt-1 sm:text-sm text-foreground-tertiary">
                {highlighted.some((p) => p.id === id) ? (
                  <mark className="bg-transparent text-inherit lg:bg-yellow-300/70 lg:text-black">
                    &quot;{quotation}&quot;
                  </mark>
                ) : (
                  `"${quotation}"`
                )}
              </blockquote>
            ))}
          </SourceItem>
        ))}
    </div>
  )
}
