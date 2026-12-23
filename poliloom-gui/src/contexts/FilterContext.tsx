'use client'

import React, { createContext, useCallback, useContext, useState } from 'react'
import { FILTER_COUNTRIES_COOKIE, writeFilterCookie } from '@/lib/cookies'

interface FilterContextType {
  languageQids: string[] | null
  countryQids: string[]
  setCountries: (qids: string[]) => void
}

const FilterContext = createContext<FilterContextType | undefined>(undefined)

export function FilterProvider({
  languageQids,
  initialCountryQids,
  children,
}: {
  languageQids: string[] | null
  initialCountryQids: string[]
  children: React.ReactNode
}) {
  const [countryQids, setCountryQids] = useState<string[]>(initialCountryQids)

  const setCountries = useCallback((qids: string[]) => {
    writeFilterCookie(FILTER_COUNTRIES_COOKIE, qids)
    setCountryQids(qids)
  }, [])

  return (
    <FilterContext.Provider value={{ languageQids, countryQids, setCountries }}>
      {children}
    </FilterContext.Provider>
  )
}

export function useFilters() {
  const context = useContext(FilterContext)
  if (context === undefined) {
    throw new Error('useFilters must be used within a FilterProvider')
  }
  return context
}
