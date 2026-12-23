import { render, screen } from '@testing-library/react'
import { passage } from '@/test/factories'
import type { SourceResponse } from '@/types'
import { StatementSource } from './StatementSource'

const source: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test_Politician',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

it('links to the original page and marks only the selected quotation', () => {
  const passages = [passage('p1', 'first quote'), passage('p2', 'second quote', 1)]
  render(
    <StatementSource
      evidence={[{ source, passages }]}
      activeSourceId={source.id}
      highlighted={[passages[1]]}
      onViewSource={vi.fn()}
    />,
  )

  const link = screen.getByRole('link', { name: source.url })
  expect(link).toHaveAttribute('href', source.url)
  expect(link).toHaveAttribute('target', '_blank')
  expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  expect(screen.getByText('"first quote"')).toBeInTheDocument()
  expect(screen.getByRole('mark')).toHaveTextContent('"second quote"')
})

it('still offers the source when it has no quotations', () => {
  render(
    <StatementSource
      activeSourceId={null}
      highlighted={[]}
      evidence={[{ source, passages: [] }]}
      onViewSource={vi.fn()}
    />,
  )
  expect(screen.getByRole('button', { name: 'View source', description: source.url })).toBeEnabled()
  expect(screen.queryByRole('blockquote')).not.toBeInTheDocument()
})
