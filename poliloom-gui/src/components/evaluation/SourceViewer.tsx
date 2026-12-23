import { useEffect, useState } from 'react'
import { passageRanges, sourceTextNodes } from '@/lib/passageRanges'
import type { Passage } from '@/types'

interface SourceViewerProps {
  src: string
  passages: Passage[]
}

export function SourceViewer({ src, passages }: SourceViewerProps) {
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
    const centerPassage = () => {
      for (const range of ranges) {
        const rect = range.getBoundingClientRect()
        if (!rect.height) continue
        view.scrollBy({ top: rect.top + (rect.height - view.innerHeight) / 2, behavior: 'smooth' })
        break
      }
    }
    centerPassage()
    view.addEventListener('resize', centerPassage)
    return () => view.removeEventListener('resize', centerPassage)
  }, [nodes, passages])

  return (
    <iframe
      src={src}
      className="w-full flex-1 min-h-0 border-0"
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
