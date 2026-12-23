'use client'

import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { useRouter } from 'next/navigation'
import { Spinner } from '@/components/ui/Spinner'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'
import { best_description, best_label } from '@/lib/labels'
import type { SearchEntity } from '@/types'

export function SearchBox() {
  const router = useRouter()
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

  function changeQuery(value: string) {
    setQuery(value)
    setIsLoading(Boolean(value))
    if (!value) {
      setResults([])
      setActiveIndex(-1)
    }
  }

  function select(qid: string) {
    changeQuery('')
    router.push(`/politician/${qid}`)
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (!isOpen) return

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
        if (activeIndex >= 0) select(results[activeIndex].wikidata_id)
        break
      case 'Escape':
        event.preventDefault()
        setResults([])
        setActiveIndex(-1)
        break
    }
  }

  return (
    <div ref={containerRef} className="relative flex-1 max-w-96 min-w-0">
      <input
        className="control w-full aria-busy:pe-11"
        type="text"
        placeholder="Search politicians…"
        aria-label="Search politicians"
        value={query}
        onChange={(event) => changeQuery(event.target.value)}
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
          className="max-sm:fixed max-sm:inset-x-3 sm:absolute z-10 mt-1 sm:w-full wrap-anywhere bg-surface border border-border-strong rounded-md shadow-lg max-h-60 overflow-auto"
        >
          {results.map(({ wikidata_id, terms }, index) => {
            const description = best_description(terms, labelLanguages)
            const isActive = activeIndex === index
            return (
              <li
                key={wikidata_id}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={isActive}
                onClick={() => select(wikidata_id)}
                onMouseMove={() => setActiveIndex(index)}
                className={`cursor-pointer px-3 py-2 ${isActive ? 'bg-accent-muted' : ''}`}
              >
                <div className="text-foreground">
                  {best_label(terms, labelLanguages, wikidata_id)}
                </div>
                <div className="text-foreground-muted text-sm">
                  {description && `${description} · `}
                  {wikidata_id}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
