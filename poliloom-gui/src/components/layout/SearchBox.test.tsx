import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { mockFetch, mockRouterPush, mockUseLabelLanguages } from '@/test/mocks'
import type { SearchEntity } from '@/types'
import { SearchBox } from './SearchBox'

const politicians = [
  {
    wikidata_id: 'Q567',
    terms: {
      labels: { en: 'Angela Merkel', ja: 'アンゲラ・メルケル' },
      descriptions: { en: 'German politician', ja: 'ドイツの政治家' },
      aliases: {},
    },
  },
  {
    wikidata_id: 'Q2515',
    terms: {
      labels: { en: 'Helmut Kohl' },
      descriptions: {},
      aliases: {},
    },
  },
] satisfies SearchEntity[]

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
})

async function openResults() {
  mockFetch.mockResolvedValueOnce(Response.json(politicians))
  const input = screen.getByRole('combobox')
  fireEvent.change(input, { target: { value: 'German politician' } })
  await screen.findByRole('listbox')
  return input
}

it('searches politicians, shows localized results and clears the search after opening a result', async () => {
  mockUseLabelLanguages.mockReturnValue(['ja'])
  mockFetch.mockResolvedValueOnce(Response.json(politicians))
  render(<SearchBox />)
  expect(mockFetch).not.toHaveBeenCalled()
  const input = screen.getByRole('combobox')
  fireEvent.change(input, { target: { value: 'Angela & Merkel' } })

  const result = await screen.findByRole('option', { name: /アンゲラ・メルケル/ })
  expect(result).toHaveTextContent('ドイツの政治家 · Q567')
  expect(mockFetch).toHaveBeenCalledWith(
    '/api/entities/search?type=politician&q=Angela%20%26%20Merkel',
    expect.anything(),
  )

  fireEvent.click(result)
  expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q567')

  expect(input).toHaveValue('')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

it('wraps keyboard navigation in both directions and opens the highlighted result on Enter', async () => {
  render(<SearchBox />)
  const input = await openResults()
  const [first, last] = screen.getAllByRole('option')

  fireEvent.keyDown(input, { key: 'ArrowDown' })
  expect(first).toHaveAttribute('aria-selected', 'true')
  expect(input).toHaveAttribute('aria-activedescendant', first.id)

  fireEvent.keyDown(input, { key: 'ArrowUp' })
  expect(last).toHaveAttribute('aria-selected', 'true')

  fireEvent.keyDown(input, { key: 'ArrowDown' })
  expect(first).toHaveAttribute('aria-selected', 'true')

  fireEvent.keyDown(input, { key: 'ArrowDown' })
  fireEvent.keyDown(input, { key: 'Enter' })
  expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q2515')
  expect(input).toHaveValue('')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

it.each(['Escape', 'an outside click'])(
  'dismisses the results with %s without clearing the input',
  async (action) => {
    render(<SearchBox />)
    const input = await openResults()
    fireEvent.keyDown(input, { key: 'ArrowDown' })

    if (action === 'Escape') fireEvent.keyDown(input, { key: 'Escape' })
    else fireEvent.mouseDown(document.body)

    expect(input).toHaveValue('German politician')
    expect(input).toHaveAttribute('aria-expanded', 'false')
    expect(input).not.toHaveAttribute('aria-activedescendant')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  },
)

it('stops loading when cleared and ignores results that arrive afterward', async () => {
  const { promise, resolve } = Promise.withResolvers<Response>()
  mockFetch.mockReturnValueOnce(promise)
  render(<SearchBox />)
  const input = screen.getByRole('combobox')

  fireEvent.change(input, { target: { value: 'Angela' } })
  expect(input).toHaveAttribute('aria-busy', 'true')

  fireEvent.change(input, { target: { value: '' } })
  expect(input).toHaveAttribute('aria-busy', 'false')

  await act(async () => resolve(Response.json(politicians)))
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

it('stops loading and hides prior results when a search fails', async () => {
  render(<SearchBox />)
  const input = await openResults()
  mockFetch.mockResolvedValueOnce(new Response(null, { status: 500 }))

  fireEvent.change(input, { target: { value: 'Angela' } })

  await waitFor(() => expect(input).toHaveAttribute('aria-busy', 'false'))
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})
