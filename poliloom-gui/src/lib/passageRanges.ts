import type { Passage } from '@/types'

/** Pravda numbers body text nodes, including hidden and whitespace-only nodes. */
export function sourceTextNodes(document: Document): Text[] {
  document.body.normalize()
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  const nodes: Text[] = []
  while (walker.nextNode()) {
    const node = walker.currentNode as Text
    if (!node.parentElement?.closest('script, style, noscript, template')) nodes.push(node)
  }
  return nodes
}

export function passageRanges(nodes: Text[], passages: Passage[]): Range[] {
  const ranges: Range[] = []
  for (const { start_node, start_offset, end_node, end_offset } of passages) {
    const start = nodes[start_node]
    const end = nodes[end_node]
    // Never guess a different occurrence if the browser cannot resolve a range.
    if (
      !start ||
      !end ||
      start_offset < 0 ||
      end_offset < 0 ||
      start_offset > start.length ||
      end_offset > end.length
    )
      continue
    const range = start.ownerDocument.createRange()
    range.setStart(start, start_offset)
    range.setEnd(end, end_offset)
    if (!range.collapsed) ranges.push(range)
  }
  return ranges
}
