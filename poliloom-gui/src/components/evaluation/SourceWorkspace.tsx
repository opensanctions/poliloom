import {
  createContext,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import type { Proposal } from '@/lib/actions'
import type { SourceResponse } from '@/types'
import { Page } from '@/components/layout/Page'
import { SourceViewer } from './SourceViewer'

interface SourceSelection {
  sourceId: string
  proposalKey: string | null
}

interface SourceNavigation {
  selection: SourceSelection | null
  viewSource: (selection: SourceSelection, opener: HTMLButtonElement) => void
  highlight: (proposal: Proposal) => void
}

const SourceNavigation = createContext<SourceNavigation | null>(null)

export function useSourceNavigation() {
  const navigation = useContext(SourceNavigation)
  if (!navigation) throw new Error('Source navigation requires a SourceWorkspace')
  return navigation
}

function firstSelection(proposals: Proposal[], sources: SourceResponse[]): SourceSelection | null {
  for (const proposal of proposals) {
    const evidence = proposal.evidence.find(({ source }) => source.status === 'done')
    if (evidence) return { sourceId: evidence.source.id, proposalKey: proposal.group_key }
  }
  const source = sources.find((source) => source.status === 'done')
  return source ? { sourceId: source.id, proposalKey: null } : null
}

interface SourceWorkspaceProps {
  sources: SourceResponse[]
  proposals: Proposal[]
  sourceUrl?: (id: string) => string
  children: ReactNode
}

export function SourceWorkspace({
  sources,
  proposals,
  sourceUrl = (id) => `/api/sources/${id}/html`,
  children,
}: SourceWorkspaceProps) {
  const [selection, setSelection] = useState<SourceSelection | null>(null)
  if (!selection) {
    const initial = firstSelection(proposals, sources)
    if (initial) setSelection(initial)
  }

  const workspaceId = useId()
  const sourcePane = useRef<HTMLElement>(null)
  const [viewingSource, setViewingSource] = useState(false)
  const opener = useRef<HTMLButtonElement | null>(null)
  const activeSourceId = selection?.sourceId ?? null
  const evidence = proposals
    .find((p) => p.group_key === selection?.proposalKey)
    ?.evidence.find(({ source }) => source.id === activeSourceId)
  const source = evidence?.source ?? sources.find((s) => s.id === activeSourceId)

  function highlight(proposal: Proposal) {
    if (!activeSourceId || selection?.proposalKey === proposal.group_key) return
    if (proposal.evidence.some(({ source }) => source.id === activeSourceId)) {
      setSelection({ sourceId: activeSourceId, proposalKey: proposal.group_key })
    }
  }

  function viewSource(next: SourceSelection, button: HTMLButtonElement) {
    opener.current = button
    setSelection(next)

    // Only replacing the review pane is navigation. CSS owns the split layout.
    if (!sourcePane.current?.checkVisibility()) {
      window.history.pushState({ sourceWorkspace: workspaceId }, '')
      setViewingSource(true)
    }
  }

  useEffect(() => {
    function onPopState(event: PopStateEvent) {
      setViewingSource(event.state?.sourceWorkspace === workspaceId)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [workspaceId])

  useEffect(() => {
    if (!viewingSource) opener.current?.focus({ preventScroll: true })
  }, [viewingSource])

  const toolbar = viewingSource && (
    <>
      <button
        className="button button-quiet shrink-0"
        autoFocus
        onClick={() => window.history.back()}
      >
        ← Back
      </button>
      <span className="truncate text-sm" title={source?.url}>
        {source?.url}
      </span>
    </>
  )

  return (
    <Page toolbar={toolbar}>
      <div className="grid flex-1 min-h-0 grid-cols-1 grid-rows-1 lg:grid-cols-[min(50%,46rem)_1fr] wrap-anywhere">
        <div className={`flex flex-col min-w-0 ${viewingSource ? 'max-lg:hidden' : ''}`}>
          <SourceNavigation value={{ selection, viewSource, highlight }}>
            {children}
          </SourceNavigation>
        </div>
        <section
          ref={sourcePane}
          aria-label="Source"
          className={`flex flex-col min-w-0 lg:border-l lg:border-border ${viewingSource ? '' : 'max-lg:hidden'}`}
        >
          {selection ? (
            <SourceViewer
              key={selection.sourceId}
              src={sourceUrl(selection.sourceId)}
              passages={evidence?.passages ?? []}
            />
          ) : (
            <p className="m-auto max-w-sm p-6 text-center text-foreground-muted">
              Choose a source to read it alongside the proposals.
            </p>
          )}
        </section>
      </div>
    </Page>
  )
}
