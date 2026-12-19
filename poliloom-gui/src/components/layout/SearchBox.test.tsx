import { fireEvent, render, screen } from '@testing-library/react'
import { searchEntity, terms } from '@/test/factories'
import { mockFetch, mockRouterPush } from '@/test/mocks'
import { SearchBox } from './SearchBox'

it('searches politician entities and opens the selected QID for review', async () => {
  mockFetch.mockResolvedValueOnce(
    Response.json([searchEntity({ wikidata_id: 'Q42', terms: terms({ en: 'Douglas Adams' }) })]),
  )
  render(<SearchBox />)
  fireEvent.change(screen.getByRole('combobox'), { target: { value: 'Douglas A' } })
  fireEvent.click(await screen.findByRole('option', { name: /Douglas Adams/ }))

  expect(mockFetch).toHaveBeenCalledWith('/api/entities/search?type=politician&q=Douglas%20A')
  expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q42')
})
