import { passage } from '@/test/factories'
import { render, screen, fireEvent } from '@testing-library/react'
import { StatementSource } from './StatementSource'
import { vi } from 'vitest'
import { ActionEvidence, SourceResponse } from '@/types'

const mockOnShowSource = vi.fn()

const mockSource: SourceResponse = {
  id: 'archived-1',
  url: 'https://en.wikipedia.org/wiki/Test_Politician',
  fetch_timestamp: '2024-01-01T00:00:00Z',
  status: 'done',
  language_qids: [],
}

const mockEvidence: ActionEvidence = {
  source: mockSource,
  passages: [passage('p0', 'test quote')],
}

describe('StatementSource', () => {
  describe('View button behavior', () => {
    it('renders View button when evidence exists', () => {
      render(<StatementSource evidence={[mockEvidence]} onViewSource={mockOnShowSource} />)

      const viewButton = screen.getByRole('button', { name: /View/ })
      expect(viewButton).toBeInTheDocument()
      expect(viewButton).toHaveTextContent('View source')
    })

    it('shows "Viewing" text when the selected source matches', () => {
      render(
        <StatementSource
          evidence={[mockEvidence]}
          selection={mockEvidence}
          onViewSource={mockOnShowSource}
        />,
      )

      const viewButton = screen.getByRole('button', { name: /Viewing/ })
      expect(viewButton).toBeInTheDocument()
      expect(viewButton).toHaveTextContent('Viewing source')
    })

    it('shows "View" text when the selected source does not match', () => {
      render(
        <StatementSource
          evidence={[mockEvidence]}
          selection={{ ...mockEvidence, source: { ...mockSource, id: 'other-page' } }}
          onViewSource={mockOnShowSource}
        />,
      )

      const viewButton = screen.getByRole('button', { name: /View/ })
      expect(viewButton).toHaveTextContent('View source')
      expect(viewButton).not.toHaveTextContent('Viewing')
    })

    it('calls onViewSource with the evidence source and quotes when View is clicked', () => {
      render(<StatementSource evidence={[mockEvidence]} onViewSource={mockOnShowSource} />)

      const viewButton = screen.getByRole('button', { name: /View/ })
      fireEvent.click(viewButton)

      expect(mockOnShowSource).toHaveBeenCalledTimes(1)
      expect(mockOnShowSource).toHaveBeenCalledWith(mockEvidence)
    })

    it('does not render when evidence is empty', () => {
      render(<StatementSource evidence={[]} onViewSource={mockOnShowSource} />)

      expect(screen.queryByRole('button', { name: /View/ })).not.toBeInTheDocument()
    })

    it('identifies the specific source for a focused viewer button', () => {
      render(
        <StatementSource
          evidence={[mockEvidence]}
          selection={mockEvidence}
          onViewSource={mockOnShowSource}
        />,
      )

      const viewButton = screen.getByRole('button', { name: /Viewing/ })
      expect(viewButton).toHaveAccessibleDescription(mockSource.url)
    })
  })

  describe('supporting quotes display', () => {
    it('renders supporting quotes when provided', () => {
      const evidenceWithQuotes: ActionEvidence = {
        source: mockSource,
        passages: [passage('p1', 'first quote'), passage('p2', 'second quote', 1)],
      }

      render(<StatementSource evidence={[evidenceWithQuotes]} onViewSource={mockOnShowSource} />)

      expect(screen.getByText('"first quote"')).toBeInTheDocument()
      expect(screen.getByText('"second quote"')).toBeInTheDocument()
    })

    it('does not render quotes section when passages is empty', () => {
      const evidenceEmptyQuotes: ActionEvidence = {
        source: mockSource,
        passages: [],
      }

      render(<StatementSource evidence={[evidenceEmptyQuotes]} onViewSource={mockOnShowSource} />)

      expect(screen.queryByRole('blockquote')).not.toBeInTheDocument()
    })
  })

  describe('URL display', () => {
    it('renders source URL as a link', () => {
      render(<StatementSource evidence={[mockEvidence]} onViewSource={mockOnShowSource} />)

      const link = screen.getByRole('link', { name: mockSource.url })
      expect(link).toHaveAttribute('href', mockSource.url)
      expect(link).toHaveAttribute('target', '_blank')
      expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    })
  })
})
