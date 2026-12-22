import { useEffect, useState } from 'react'
import { passageRanges, sourceTextNodes } from '@/lib/passageRanges'
import type { Passage } from '@/types'

interface SourceViewerProps {
  pageId: string
  apiBasePath: string
  passages: Passage[]
}

export function SourceViewer({ pageId, apiBasePath, passages }: SourceViewerProps) {
  const [nodes, setNodes] = useState<Text[]>([])

  useEffect(() => {
    const view = nodes[0]?.ownerDocument.defaultView
    if (!view?.CSS?.highlights) return

    const ranges = passageRanges(nodes, passages)
    if (!ranges.length) {
      view.CSS.highlights.delete('poliloom')
      return
    }
    view.CSS.highlights.set('poliloom', new Highlight(...ranges))
    for (const range of ranges) {
      const rect = range.getBoundingClientRect()
      if (!rect.height) continue
      view.scrollBy({ top: rect.top + (rect.height - view.innerHeight) / 2, behavior: 'smooth' })
      break
    }
  }, [nodes, passages])

  return (
    <iframe
      src={`${apiBasePath}/${pageId}/html`}
      className="w-full h-full border-0"
      title="Source"
      sandbox="allow-same-origin"
      onLoad={(event) => {
        const iframe = event.currentTarget
        const document = iframe.contentDocument
        if (
          !document?.body ||
          document.URL !== iframe.src ||
          document.contentType !== 'text/html'
        ) {
          setNodes([])
          return
        }
        const style = document.createElement('style')
        style.textContent =
          '::highlight(poliloom) { background-color: rgb(253 224 71 / 70%); color: black; }'
        document.head.append(style)
        setNodes(sourceTextNodes(document))
      }}
    />
  )
}
