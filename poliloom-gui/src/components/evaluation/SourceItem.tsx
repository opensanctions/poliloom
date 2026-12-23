import { useId } from 'react'
import { useSourceNavigation } from './SourceNavigation'
import type { Passage, SourceResponse, SourceStatus } from '@/types'
import { Button } from '@/components/ui/Button'
import { Spinner } from '@/components/ui/Spinner'

const failureDescriptions: Record<Exclude<SourceStatus, 'processing' | 'done'>, string> = {
  fetch_error: 'Could not load page',
  invalid_content: 'No readable content',
  browser_error: 'Browser error',
  enrichment_error: 'Enrichment failed',
  internal_error: 'Internal error',
}

function formatSourceFailure({ status, http_status_code: code }: SourceResponse) {
  if (status === 'processing' || status === 'done') return null
  const description = failureDescriptions[status]
  return code == null || code < 400 ? description : `${description} (HTTP ${code})`
}

interface SourceItemProps {
  page: SourceResponse
  citation?: { proposalKey: string; passages: Passage[] }
}

export function SourceItem({ page, citation }: SourceItemProps) {
  const { selection, viewSource } = useSourceNavigation()
  const proposalKey = citation?.proposalKey ?? null
  const isActive =
    selection?.sourceId === page.id && (!citation || selection.proposalKey === proposalKey)
  const urlId = useId()
  const canView = page.status === 'done' || page.status === 'enrichment_error'
  const failure = formatSourceFailure(page)

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <a
          id={urlId}
          href={page.url}
          target="_blank"
          rel="noopener noreferrer"
          className="text-sm text-accent-foreground hover:underline truncate min-w-0 max-w-full basis-28 sm:basis-52 grow focus:whitespace-normal focus:wrap-anywhere"
          title={page.url}
        >
          {page.url}
        </a>
        <Button
          size="small"
          variant="secondary"
          aria-current={isActive}
          onClick={() => viewSource({ sourceId: page.id, proposalKey })}
          className="ms-auto shrink-0 whitespace-nowrap lg:aria-current:bg-accent lg:aria-current:text-white"
          aria-describedby={urlId}
          disabled={!canView}
        >
          {citation?.passages.length ? 'View passage' : 'View source'}
        </Button>
        {page.status === 'processing' && (
          <div className="ml-auto flex shrink-0 items-center gap-2 text-sm">
            <Spinner />
            Processing
          </div>
        )}
        {failure && <span className="ml-auto shrink-0 text-sm text-danger">{failure}</span>}
      </div>
      {citation?.passages.map(({ id, quotation }) => (
        <blockquote key={id} className="mt-1 sm:text-sm text-foreground-muted">
          {isActive ? (
            <mark className="bg-transparent text-inherit lg:bg-yellow-300/70 lg:text-black">
              &quot;{quotation}&quot;
            </mark>
          ) : (
            `"${quotation}"`
          )}
        </blockquote>
      ))}
    </div>
  )
}
