import { ActionEvidence, SourceResponse } from '@/types'
import { SourceItem } from './SourceItem'

interface StatementSourceProps {
  evidence: ActionEvidence[]
  activeSourceId?: string | null
  onViewSource?: (source: SourceResponse, quotes?: string[]) => void
}

export function StatementSource({ evidence, activeSourceId, onViewSource }: StatementSourceProps) {
  if (evidence.length === 0) {
    return null
  }

  return (
    <div className="space-y-2">
      {evidence
        .toSorted((a, b) => a.source.url.localeCompare(b.source.url))
        .map((ref) => (
          <SourceItem
            key={ref.id}
            page={ref.source}
            isActive={activeSourceId === ref.source.id}
            onView={() => onViewSource?.(ref.source, ref.supporting_quotes ?? undefined)}
            label="View source"
            activeLabel="Viewing source"
          >
            {ref.supporting_quotes?.map((quote, index) => (
              <blockquote key={index} className="mt-1 text-sm text-foreground-tertiary">
                &quot;{quote}&quot;
              </blockquote>
            ))}
          </SourceItem>
        ))}
    </div>
  )
}
