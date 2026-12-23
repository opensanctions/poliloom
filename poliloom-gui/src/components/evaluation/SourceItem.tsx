import { useId } from 'react'
import { SourceResponse } from '@/types'
import { Button } from '@/components/ui/Button'
import { Spinner } from '@/components/ui/Spinner'
import { formatSourceFailure } from './sourceStatus'

interface SourceItemProps {
  page: SourceResponse
  isActive: boolean
  onView: () => void
  label?: string
  children?: React.ReactNode
}

export function SourceItem({ page, isActive, onView, label = 'View', children }: SourceItemProps) {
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
          className="text-sm text-accent-foreground dark:text-accent-foreground-hover hover:underline truncate min-w-0 max-w-full basis-28 sm:basis-52 grow focus:whitespace-normal focus:wrap-anywhere"
          title={page.url}
        >
          {page.url}
        </a>
        <Button
          size="small"
          variant="info"
          aria-current={isActive}
          onClick={onView}
          className="ms-auto shrink-0 whitespace-nowrap lg:aria-current:bg-accent lg:aria-current:text-accent-on-solid"
          aria-describedby={urlId}
          disabled={!canView}
        >
          {label}
        </Button>
        {page.status === 'processing' && (
          <div className="ml-auto flex shrink-0 items-center gap-2 text-sm">
            <Spinner />
            Processing
          </div>
        )}
        {failure && (
          <span className="ml-auto shrink-0 text-sm text-danger-foreground">{failure}</span>
        )}
      </div>
      {children}
    </div>
  )
}
