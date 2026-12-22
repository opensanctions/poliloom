'use client'

import { useEffect, useId, useRef, useState } from 'react'
import type { ChangeEvent, InputHTMLAttributes, KeyboardEvent } from 'react'
import Link from 'next/link'
import { Input } from '@/components/ui/Input'
import { Spinner } from '@/components/ui/Spinner'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_description, best_label } from '@/lib/labels'
import type { SearchEntity } from '@/types'

type SearchBoxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'defaultValue'>

export function SearchBox({ onChange, onKeyDown, ...props }: SearchBoxProps) {
  const labelLanguages = useLabelLanguages()
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<SearchEntity[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [activeIndex, setActiveIndex] = useState(-1)
  const containerRef = useRef<HTMLDivElement>(null)
  const listId = useId()
  const isOpen = results.length > 0
  const activeOptionId = isOpen && activeIndex >= 0 ? `${listId}-${activeIndex}` : undefined

  useEffect(() => {
    if (!isOpen) return

    function handleClickOutside(event: MouseEvent) {
      if (!containerRef.current?.contains(event.target as Node)) {
        setResults([])
        setActiveIndex(-1)
      }
    }

    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [isOpen])

  useEffect(() => {
    if (!query) return

    const controller = new AbortController()
    const { signal } = controller

    async function search() {
      let matches: SearchEntity[] = []
      try {
        const url = `/api/entities/search?type=politician&q=${encodeURIComponent(query)}`
        const res = await fetch(url, { signal })
        if (res.ok) matches = await res.json()
      } catch {
        // Treat a failed search as having no results.
      }

      if (signal.aborted) return
      setResults(matches)
      setIsLoading(false)
      setActiveIndex(-1)
    }

    search()
    return () => controller.abort()
  }, [query])

  useEffect(() => {
    if (activeOptionId) {
      document.getElementById(activeOptionId)?.scrollIntoView({ block: 'nearest' })
    }
  }, [activeOptionId])

  function clearSearch() {
    setQuery('')
    setResults([])
    setIsLoading(false)
    setActiveIndex(-1)
  }

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    onChange?.(event)
    if (event.defaultPrevented) return

    const value = event.currentTarget.value
    if (value) {
      setQuery(value)
      setIsLoading(true)
    } else {
      clearSearch()
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    onKeyDown?.(event)
    if (!isOpen || event.defaultPrevented) return

    switch (event.key) {
      case 'ArrowDown':
        event.preventDefault()
        setActiveIndex((prev) => (prev + 1) % results.length)
        break
      case 'ArrowUp':
        event.preventDefault()
        setActiveIndex((prev) => (prev <= 0 ? results.length - 1 : prev - 1))
        break
      case 'Enter':
        event.preventDefault()
        // Activate the existing result link without moving focus out of the input.
        if (activeOptionId) document.getElementById(activeOptionId)?.click()
        break
      case 'Escape':
        event.preventDefault()
        setResults([])
        setActiveIndex(-1)
        break
    }
  }

  return (
    <div ref={containerRef} className="relative w-96">
      <Input
        type="text"
        placeholder="Search politicians..."
        {...props}
        value={query}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={isOpen}
        aria-controls={isOpen ? listId : undefined}
        aria-activedescendant={activeOptionId}
        aria-busy={isLoading}
      />
      {isLoading && (
        <div className="absolute right-3 top-1/2 -translate-y-1/2">
          <Spinner />
        </div>
      )}

      {isOpen && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Politicians"
          className="absolute z-10 mt-1 w-full bg-surface border border-border-strong rounded-md shadow-lg max-h-60 overflow-auto"
        >
          {results.map(({ wikidata_id, terms }, index) => {
            const description = best_description(terms, labelLanguages)
            const isActive = activeIndex === index
            return (
              <li key={wikidata_id} role="presentation">
                <Link
                  id={`${listId}-${index}`}
                  href={`/politician/${wikidata_id}`}
                  prefetch={false}
                  tabIndex={-1}
                  role="option"
                  aria-selected={isActive}
                  onNavigate={clearSearch}
                  onMouseMove={() => setActiveIndex(index)}
                  className={`block px-3 py-2 ${isActive ? 'bg-accent-muted' : ''}`}
                >
                  <div className="text-foreground">
                    {best_label(terms, labelLanguages, wikidata_id)}
                  </div>
                  <div className="text-foreground-muted text-sm">
                    {description && `${description} · `}
                    {wikidata_id}
                  </div>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
