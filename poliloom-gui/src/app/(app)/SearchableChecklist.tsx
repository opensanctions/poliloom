import { useMemo, useRef, useState, type ReactNode } from 'react'
import { normalizeSearch } from '@/lib/labels'

export interface Option {
  qid: string
  label: string
  nativeName?: string
}

interface ChecklistProps {
  name: string
  children: ReactNode
  options: Option[]
  selected: string[]
  onChange: (qids: string[]) => void
}

export function SearchableChecklist({
  name,
  options,
  selected,
  onChange,
  children,
}: ChecklistProps) {
  const [query, setQuery] = useState('')
  // Pin only the choices present on opening, so toggling never moves a row.
  const [pinned] = useState(() => new Set(selected))
  const actions = useRef<HTMLDivElement>(null)
  const ordered = useMemo(
    () =>
      options.toSorted(
        (a, b) =>
          Number(pinned.has(b.qid)) - Number(pinned.has(a.qid)) ||
          a.label.localeCompare(b.label, 'en'),
      ),
    [options, pinned],
  )
  const term = normalizeSearch(query)
  const matches = term
    ? ordered.filter(
        ({ label, nativeName }) =>
          normalizeSearch(label).includes(term) ||
          (nativeName && normalizeSearch(nativeName).includes(term)),
      )
    : ordered

  function toggle(qid: string) {
    onChange(selected.includes(qid) ? selected.filter((id) => id !== qid) : [...selected, qid])
  }

  return (
    <>
      <input
        className="control w-full"
        type="search"
        aria-label={`Search ${name}`}
        placeholder={`Search ${name}…`}
        autoComplete="off"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.nativeEvent.isComposing && term && matches.length === 1) {
            e.preventDefault()
            toggle(matches[0].qid)
            setQuery('')
          }
        }}
      />
      {matches.length > 1 && (
        <button
          className="sr-only focus:not-sr-only focus:text-accent-foreground"
          type="button"
          onClick={() => actions.current?.focus()}
        >
          Skip to actions
        </button>
      )}
      <div className="mt-2 max-h-48 sm:max-h-60 overflow-y-auto rounded-md border border-border">
        {matches.map(({ qid, label, nativeName }) => (
          <label
            key={qid}
            className="flex min-h-12 cursor-pointer items-center gap-3 px-3 py-2 hover:bg-surface-hover has-checked:bg-accent-muted has-checked:text-accent-on-muted"
          >
            <input
              type="checkbox"
              className="size-4 shrink-0 accent-accent"
              checked={selected.includes(qid)}
              onChange={() => toggle(qid)}
            />
            <bdi className="wrap-anywhere font-medium">{nativeName || label}</bdi>
            {nativeName && nativeName !== label && (
              <bdi className="ms-auto wrap-anywhere text-end text-sm text-foreground-muted">
                {label}
              </bdi>
            )}
          </label>
        ))}
        {!matches.length && <p className="p-3 text-sm text-foreground-muted">No matching {name}</p>}
      </div>
      <div ref={actions} tabIndex={-1} role="group" aria-label="Checklist actions">
        {children}
      </div>
    </>
  )
}
