import { screen, waitFor, render, fireEvent } from '@testing-library/react'
import {
  mockUseSearchParams,
  mockRouterPush,
  mockRouterReplace,
  mockFetch,
  defaultFiltersContext,
  mockSetLanguages,
  mockSetCountries,
  mockUseFilters,
  mockUseLabelLanguages,
} from '@/test/mocks'
import { HomeContent } from './HomeContent'
import { country, language, labelTerms } from '@/test/factories'

describe('Home page', () => {
  it('offers the tutorial instead of claiming work before the first session', () => {
    render(<HomeContent tutorialCompleted={false} languages={[]} countries={[]} />)
    expect(screen.getByRole('link', { name: 'Start Tutorial' })).toHaveAttribute(
      'href',
      '/tutorial',
    )
    expect(screen.queryByRole('button', { name: 'Start Your Session' })).not.toBeInTheDocument()
    expect(mockFetch).not.toHaveBeenCalled()
  })

  it('claims a politician only when starting a session and navigates to its QID', async () => {
    mockFetch.mockResolvedValueOnce(Response.json({ wikidata_id: 'Q12345' }))
    mockUseFilters.mockReturnValue({
      ...defaultFiltersContext,
      languageQids: ['Q1860'],
      countryQids: ['Q30'],
    })
    render(<HomeContent tutorialCompleted languages={[]} countries={[]} />)

    expect(mockFetch).not.toHaveBeenCalled()
    expect(screen.queryByRole('link', { name: 'Start Tutorial' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Start Your Session' }))

    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockFetch).toHaveBeenCalledExactlyOnceWith(
      '/api/politicians/claim?languages=Q1860&countries=Q30',
      { method: 'POST' },
    )
  })

  it('navigates to the empty result URL after a null claim', async () => {
    mockFetch.mockResolvedValueOnce(Response.json({ wikidata_id: null }))
    render(<HomeContent tutorialCompleted languages={[]} countries={[]} />)

    fireEvent.click(screen.getByRole('button', { name: 'Start Your Session' }))

    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/?empty=1'))
  })

  it('shows the empty result from the URL and clears it when filters change', () => {
    const home = () => (
      <HomeContent tutorialCompleted languages={[language({ sources_count: 10 })]} countries={[]} />
    )
    const { rerender } = render(home())
    mockUseSearchParams.mockReturnValue(new URLSearchParams('empty=1'))
    rerender(home())
    expect(screen.getByText(/No politicians found for your current filters/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Start Your Session' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: /English/ }))

    expect(mockSetLanguages).toHaveBeenCalledWith(['Q1860'])
    expect(mockRouterReplace).toHaveBeenCalledWith('/')
    mockUseSearchParams.mockReturnValue(new URLSearchParams())
    rerender(home())
    expect(screen.getByRole('button', { name: 'Start Your Session' })).not.toBeDisabled()
    expect(mockFetch).not.toHaveBeenCalled()
  })
})

describe('Home Page (Filter Selection)', () => {
  it('prevents removing the last selected language', () => {
    mockUseFilters.mockReturnValue({
      ...defaultFiltersContext,
      languageQids: ['Q1860'],
    })

    render(
      <HomeContent
        tutorialCompleted
        languages={[language({ sources_count: 10 })]}
        countries={[]}
      />,
    )

    expect(screen.getByRole('button', { name: /English/ })).toBeDisabled()
  })

  it('renders filter options in the browser language', () => {
    mockUseLabelLanguages.mockReturnValue(['sv'])

    render(
      <HomeContent
        tutorialCompleted
        languages={[
          language({ sources_count: 10, terms: labelTerms({ en: 'English', sv: 'Engelska' }) }),
        ]}
        countries={[
          country({
            citizenships_count: 10,
            terms: labelTerms({ en: 'United States', sv: 'USA' }),
          }),
        ]}
      />,
    )

    expect(screen.getByRole('button', { name: /Engelska/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /USA/ })).toBeInTheDocument()
  })

  it('finds countries without suggestions by unaccented name and clears the search on selection', () => {
    render(
      <HomeContent
        tutorialCompleted
        languages={[]}
        countries={[country({ wikidata_id: 'Q1008', terms: labelTerms({ en: 'Côte d’Ivoire' }) })]}
      />,
    )
    const search = screen.getByRole('textbox', { name: /countries/ })
    expect(screen.queryByRole('button', { name: /Ivoire/ })).not.toBeInTheDocument()
    fireEvent.change(search, { target: { value: 'cote' } })
    fireEvent.click(screen.getByRole('button', { name: /Côte d’Ivoire/ }))
    expect(mockSetCountries).toHaveBeenCalledWith(['Q1008'])
    expect(search).toHaveValue('')
  })
})
