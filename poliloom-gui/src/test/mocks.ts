import { vi, beforeEach } from 'vitest'

// --- Mock functions (exported for test assertions and overrides) ---

// next/navigation
export const mockRouterPush = vi.fn()
export const mockRouterReplace = vi.fn()
export const mockRouterRefresh = vi.fn()
export const mockRouterPrefetch = vi.fn()
export const mockUseParams = vi.fn()
export const mockUsePathname = vi.fn()
export const mockUseSearchParams = vi.fn()

// Contexts
export const mockUseFilters = vi.fn()
export const mockUseLabelLanguages = vi.fn()

export const mockSetCountries = vi.fn()

// Re-export the fetch mock created in test/setup.ts
export const mockFetch = vi.mocked(fetch)

// --- vi.mock calls ---

vi.mock('next/navigation', () => ({
  redirect: vi.fn((path: string) => {
    throw new Error(`Redirect to ${path}`)
  }),
  useRouter: () => ({
    push: mockRouterPush,
    replace: mockRouterReplace,
    back: vi.fn(),
    forward: vi.fn(),
    refresh: mockRouterRefresh,
    prefetch: mockRouterPrefetch,
  }),
  useParams: () => mockUseParams(),
  usePathname: () => mockUsePathname(),
  useSearchParams: () => mockUseSearchParams(),
}))

vi.mock('@/contexts/FilterContext', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/contexts/FilterContext')>()
  return {
    ...actual,
    useFilters: () => mockUseFilters(),
  }
})

vi.mock('@/contexts/LabelLanguageContext', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/contexts/LabelLanguageContext')>()
  return {
    ...actual,
    useLabelLanguages: () => mockUseLabelLanguages(),
  }
})

// --- Default return values ---

export const defaultFiltersContext = {
  languageQids: ['Q1860'],
  countryQids: [] as string[],
  setCountries: mockSetCountries,
}

// --- Reset defaults before each test ---

beforeEach(() => {
  mockUseFilters.mockReturnValue(defaultFiltersContext)
  mockUseLabelLanguages.mockReturnValue([])
  mockUseParams.mockReturnValue({})
  mockUsePathname.mockReturnValue('/')
  mockUseSearchParams.mockReturnValue(new URLSearchParams())
  mockSetCountries.mockClear()
})
