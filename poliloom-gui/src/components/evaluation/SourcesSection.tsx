import { SourceResponse } from '@/types'
import { SourceItem } from './SourceItem'
import { AddSourceForm } from './AddSourceForm'

interface SourcesSectionProps {
  sources: SourceResponse[]
  activeSourceId: string | null
  processingFailed?: boolean
  onViewSource: (source: SourceResponse) => void
  onAddSource?: (url: string) => Promise<void>
}

export function SourcesSection({
  sources,
  activeSourceId,
  processingFailed,
  onViewSource,
  onAddSource,
}: SourcesSectionProps) {
  return (
    <div>
      <h2 className="text-xl font-semibold text-foreground mb-4">Sources</h2>
      <div role="status">
        {processingFailed && (
          <p className="mb-4 text-sm text-danger-foreground">
            We couldn&apos;t finish processing a source. You can keep reviewing or try again later.
          </p>
        )}
      </div>
      <div className="space-y-2">
        {[...sources]
          .sort((a, b) => a.url.localeCompare(b.url))
          .map((page) => (
            <SourceItem
              key={page.id}
              page={page}
              isActive={activeSourceId === page.id}
              onView={() => onViewSource(page)}
            />
          ))}
      </div>
      {onAddSource && (
        <div className="mt-4">
          <AddSourceForm onSubmit={onAddSource} />
        </div>
      )}
    </div>
  )
}
