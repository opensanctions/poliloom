import { describe, it, expect, beforeEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { FilterProvider, useFilters } from './FilterContext'
import { FILTER_COUNTRIES_COOKIE, deserializeFilterCookieValue, getCookie } from '@/lib/cookies'

function clearCookies() {
  for (const c of document.cookie.split(';')) {
    const name = c.split('=')[0].trim()
    if (name) document.cookie = `${name}=; Max-Age=0; Path=/`
  }
}

function makeWrapper(opts: { languageQids?: string[]; initialCountryQids?: string[] }) {
  const Wrapper = ({ children }: { children: React.ReactNode }) => (
    <FilterProvider
      languageQids={opts.languageQids ?? ['Q1860']}
      initialCountryQids={opts.initialCountryQids ?? []}
    >
      {children}
    </FilterProvider>
  )
  Wrapper.displayName = 'FilterTestWrapper'
  return Wrapper
}

beforeEach(() => {
  clearCookies()
})

describe('FilterContext', () => {
  it('seeds state from initial QID props', () => {
    const { result } = renderHook(() => useFilters(), {
      wrapper: makeWrapper({ languageQids: ['Q1860'], initialCountryQids: ['Q30'] }),
    })
    expect(result.current.languageQids).toEqual(['Q1860'])
    expect(result.current.countryQids).toEqual(['Q30'])
  })

  it('setCountries writes the cookie and updates state', () => {
    const { result } = renderHook(() => useFilters(), { wrapper: makeWrapper({}) })
    act(() => {
      result.current.setCountries(['Q30'])
    })
    expect(result.current.countryQids).toEqual(['Q30'])
    expect(deserializeFilterCookieValue(getCookie(FILTER_COUNTRIES_COOKIE) ?? undefined)).toEqual([
      'Q30',
    ])
  })

  it('throws when used outside provider', () => {
    expect(() => renderHook(() => useFilters())).toThrow(
      'useFilters must be used within a FilterProvider',
    )
  })
})
