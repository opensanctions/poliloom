import userEvent from '@testing-library/user-event'
import { screen, waitFor, render, fireEvent } from '@testing-library/react'
import {
  mockUseSearchParams,
  mockRouterPush,
  mockRouterReplace,
  mockRouterRefresh,
  mockFetch,
  defaultFiltersContext,
  mockSetCountries,
  mockUseFilters,
} from '@/test/mocks'
import { LEGACY_LANGUAGES_COOKIE } from '@/lib/cookies'
import { HomeContent } from './HomeContent'

const options = {
  languages: [
    { qid: 'Q1860', label: 'English' },
    { qid: 'Q7411', label: 'Dutch', nativeName: 'Nederlands' },
  ],
  suggestions: ['Q1860'],
  countries: [
    { qid: 'Q30', label: 'United States' },
    { qid: 'Q1008', label: 'Côte d’Ivoire' },
  ],
}

function click(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
}

describe('Reading languages', () => {
  it('requires confirmation before the tutorial and saves only the final selection', async () => {
    mockUseFilters.mockReturnValue({ ...defaultFiltersContext, languageQids: null })
    document.cookie = `${LEGACY_LANGUAGES_COOKIE}=Q1860; Path=/`
    const { rerender } = render(<HomeContent {...options} tutorialCompleted={false} />)
    expect(screen.getByRole('heading', { name: 'Let’s get you started' })).toBeVisible()
    expect(screen.queryByRole('link', { name: 'Start tutorial' })).not.toBeInTheDocument()
    const english = screen.getByRole('checkbox', { name: 'English' })
    expect(english).toBeChecked()
    fireEvent.click(english)
    expect(screen.getByRole('button', { name: 'Save languages' })).toBeDisabled()
    expect(screen.getByText('Select at least one language.')).toBeVisible()
    const search = screen.getByRole('searchbox', { name: 'Search languages' })
    fireEvent.change(search, { target: { value: 'neder' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /Nederlands/ }))
    fireEvent.change(search, { target: { value: 'Dutch' } })
    expect(screen.getByRole('checkbox', { name: /Dutch/ })).toBeChecked()
    expect(mockFetch).not.toHaveBeenCalled()

    mockFetch.mockResolvedValueOnce(Response.json({ reading_language_qids: ['Q7411'] }))
    click('Save languages')
    await waitFor(() => expect(mockRouterRefresh).toHaveBeenCalled())
    expect(mockFetch).toHaveBeenCalledExactlyOnceWith('/api/settings', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reading_language_qids: ['Q7411'] }),
    })
    expect(document.cookie).not.toContain(LEGACY_LANGUAGES_COOKIE)
    mockUseFilters.mockReturnValue({ ...defaultFiltersContext, languageQids: ['Q7411'] })
    rerender(<HomeContent {...options} tutorialCompleted={false} />)
    expect(screen.getByText('Dutch')).toBeVisible()
    expect(screen.getByRole('link', { name: 'Start tutorial' })).toHaveAttribute(
      'href',
      '/tutorial',
    )
  })

  it('pins saved choices on opening without reordering rows as they are toggled', () => {
    render(<HomeContent {...options} tutorialCompleted />)
    click('Edit languages')
    const first = () => screen.getAllByRole('checkbox')[0]
    expect(first()).toHaveAccessibleName('English')
    fireEvent.click(first())
    expect(first()).toHaveAccessibleName('English')
    expect(first()).not.toBeChecked()
  })

  it('keeps unsaved changes on failure and discards them on cancel', async () => {
    render(<HomeContent {...options} tutorialCompleted />)
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    click('Edit languages')
    fireEvent.click(screen.getByRole('checkbox', { name: /Dutch/ }))
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 503 }))
    click('Save changes')
    expect(await screen.findByRole('alert')).toHaveTextContent('Couldn’t save')
    expect(screen.getByRole('checkbox', { name: /Dutch/ })).toBeChecked()
    expect(mockRouterRefresh).not.toHaveBeenCalled()
    click('Cancel')
    expect(screen.getByText('English')).toBeVisible()
    click('Edit languages')
    expect(screen.getByRole('checkbox', { name: /Dutch/ })).not.toBeChecked()
  })
})

describe('Home page', () => {
  it('welcomes returning reviewers with their saved reading languages', () => {
    mockUseFilters.mockReturnValue({ ...defaultFiltersContext, languageQids: ['Q1860', 'Q7411'] })
    render(<HomeContent {...options} tutorialCompleted />)
    expect(screen.getByRole('heading', { name: 'Ready to review?' })).toBeVisible()
    expect(screen.getByText('English and Dutch')).toBeVisible()
  })

  it('claims work only when starting a session, using saved languages and active countries', async () => {
    mockFetch.mockResolvedValueOnce(Response.json({ wikidata_id: 'Q12345' }))
    mockUseFilters.mockReturnValue({
      ...defaultFiltersContext,
      languageQids: ['Q7411'],
      countryQids: ['Q30'],
    })
    render(<HomeContent {...options} tutorialCompleted />)
    expect(screen.getByText('United States')).toBeVisible()
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
    expect(mockFetch).not.toHaveBeenCalled()
    click('Start reviewing')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockFetch).toHaveBeenCalledExactlyOnceWith(
      '/api/politicians/claim?languages=Q7411&countries=Q30',
      { method: 'POST' },
    )
  })

  it('navigates to the empty result URL after a null claim', async () => {
    mockFetch.mockResolvedValueOnce(Response.json({ wikidata_id: null }))
    render(<HomeContent {...options} tutorialCompleted />)
    click('Start reviewing')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/?empty=1'))
  })

  it('can clear a country restriction when no work matches', () => {
    mockUseFilters.mockReturnValue({ ...defaultFiltersContext, countryQids: ['Q30'] })
    mockUseSearchParams.mockReturnValue(new URLSearchParams('empty=1'))
    render(<HomeContent {...options} tutorialCompleted />)
    click('Show all countries')
    expect(mockSetCountries).toHaveBeenCalledWith([])
    expect(mockRouterReplace).toHaveBeenCalledWith('/')
  })

  it('lets keyboard users skip the full checklist after choosing a country with Enter', async () => {
    const user = userEvent.setup()
    const view = (countryQids: string[]) => {
      mockUseFilters.mockReturnValue({ ...defaultFiltersContext, countryQids })
      return <HomeContent {...options} tutorialCompleted />
    }
    const { rerender } = render(view([]))
    click('Filter by country')
    await user.type(screen.getByRole('searchbox', { name: 'Search countries' }), 'cote{Enter}')
    expect(mockSetCountries).toHaveBeenCalledWith(['Q1008'])
    rerender(view(['Q1008']))
    await user.tab()
    expect(screen.getByRole('button', { name: 'Skip to actions' })).toHaveFocus()
    await user.keyboard('{Enter}')
    await user.tab()
    expect(screen.getByRole('button', { name: 'Clear all' })).toHaveFocus()
    await user.tab()
    expect(screen.getByRole('button', { name: 'Done' })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(screen.getByText('Côte d’Ivoire')).toBeVisible()
  })

  it('filters countries without losing choices and applies changes before Done', () => {
    const view = (countryQids: string[]) => {
      mockUseFilters.mockReturnValue({ ...defaultFiltersContext, countryQids })
      return <HomeContent {...options} tutorialCompleted />
    }
    const { rerender } = render(view([]))
    expect(screen.getByText('Worldwide')).toBeVisible()
    click('Filter by country')
    const search = screen.getByRole('searchbox', { name: 'Search countries' })
    expect(screen.getAllByRole('checkbox')).toHaveLength(2)
    fireEvent.change(search, { target: { value: 'cote' } })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Côte d’Ivoire' }))
    expect(mockSetCountries).toHaveBeenCalledWith(['Q1008'])
    rerender(view(['Q1008']))
    fireEvent.change(search, { target: { value: 'United' } })
    fireEvent.keyDown(search, { key: 'Enter' })
    expect(mockSetCountries).toHaveBeenLastCalledWith(['Q1008', 'Q30'])
    rerender(view(['Q1008', 'Q30']))
    expect(screen.getByRole('checkbox', { name: 'Côte d’Ivoire' })).toBeChecked()
    click('Done')
    expect(screen.getByText('United States, Côte d’Ivoire')).toBeVisible()
    click('Change countries')
    click('Clear all')
    expect(mockSetCountries).toHaveBeenLastCalledWith([])
    rerender(view([]))
    click('Done')
    expect(screen.getByText('Worldwide')).toBeVisible()
    expect(mockFetch).not.toHaveBeenCalled()
  })
})
