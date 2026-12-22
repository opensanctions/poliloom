import { ActionEvidence } from '@/types'
import { SourceItem } from './SourceItem'

interface StatementSourceProps {
  evidence: ActionEvidence[]
  selection?: ActionEvidence | null
  onViewSource?: (evidence: ActionEvidence) => void
}

export function StatementSource({ evidence, selection, onViewSource }: StatementSourceProps) {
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
            isActive={selection?.source.id === ref.source.id}
            onView={() => onViewSource?.(ref)}
            label="View source"
            activeLabel="Viewing source"
          >
            {ref.passages.map(({ id, quotation }) => (
              <blockquote key={id} className="mt-1 text-sm text-foreground-tertiary">
                {selection?.passages.some((p) => p.id === id) ? (
                  <mark className="bg-yellow-300/70 text-black">&quot;{quotation}&quot;</mark>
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
