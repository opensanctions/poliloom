import { SourceResponse } from '@/types'
import { SourceItem } from './SourceItem'
import { AddSourceForm } from './AddSourceForm'

interface SourcesSectionProps {
  sources: SourceResponse[]
  onAddSource?: (url: string) => Promise<void>
}

export function SourcesSection({ sources, onAddSource }: SourcesSectionProps) {
  return (
    <div>
      <h2 className="text-xl font-semibold text-foreground mb-4">Sources</h2>
      <div className="space-y-2">
        {sources.map((page) => (
          <SourceItem key={page.id} page={page} />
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
