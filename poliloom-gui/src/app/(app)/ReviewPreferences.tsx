import { startTransition, useRef, useState } from 'react'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { LEGACY_LANGUAGES_COOKIE, setCookie } from '@/lib/cookies'

export interface Option {
  qid: string
  label: string
  nativeName?: string
}

function normalize(text: string) {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim()
}

function search(options: Option[], query: string) {
  const term = normalize(query)
  return options
    .filter(
      ({ label, nativeName }) =>
        normalize(label).includes(term) || (nativeName && normalize(nativeName).includes(term)),
    )
    .sort((a, b) => a.label.localeCompare(b.label, 'en'))
}

export function LanguageEditor({
  languages,
  initial,
  onCancel,
  onSaved,
}: {
  languages: Option[]
  initial: string[]
  onCancel?: () => void
  onSaved: () => void
}) {
  const [selected, setSelected] = useState(initial)
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState<'idle' | 'saving' | 'error'>('idle')
  // Pin the original selection, not the draft, so rows never jump under the cursor.
  const matches = search(languages, query).sort(
    (a, b) => Number(initial.includes(b.qid)) - Number(initial.includes(a.qid)),
  )

  async function save() {
    setStatus('saving')
    try {
      const response = await fetch('/api/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reading_language_qids: selected }),
      })
      if (!response.ok) throw new Error(`PATCH /api/settings: ${response.status}`)
    } catch {
      setStatus('error')
      return
    }
    setCookie(LEGACY_LANGUAGES_COOKIE, '', 0)
    startTransition(onSaved)
  }

  return (
    <fieldset className="min-w-0" disabled={status === 'saving'}>
      <legend className="text-lg font-semibold text-foreground">
        What languages can you read?
      </legend>
      <p className="mt-1 mb-4 text-sm text-foreground-tertiary">
        {!onCancel && initial.length > 0
          ? 'Check our suggestions and add any other languages you can read.'
          : 'Select all the languages you can read to help us find sources for you.'}
      </p>
      <Input
        type="search"
        aria-label="Search languages"
        placeholder="Search languages…"
        autoComplete="off"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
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
              onChange={(e) =>
                setSelected(
                  e.target.checked ? [...selected, qid] : selected.filter((id) => id !== qid),
                )
              }
            />
            <bdi className="wrap-anywhere font-medium">{nativeName || label}</bdi>
            {nativeName && nativeName !== label && (
              <bdi className="ms-auto wrap-anywhere text-end text-sm text-foreground-tertiary">
                {label}
              </bdi>
            )}
          </label>
        ))}
        {!matches.length && (
          <p className="p-3 text-sm text-foreground-tertiary">No matching languages</p>
        )}
      </div>
      {status === 'error' && (
        <p role="alert" className="mt-3 text-sm text-danger-foreground">
          Couldn’t save your languages. Please try again.
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
        <p role="status" className="me-auto text-sm text-foreground-tertiary">
          {selected.length ? `${selected.length} selected` : 'Select at least one language.'}
        </p>
        <div className="flex gap-2">
          {onCancel && (
            <Button variant="secondary" onClick={onCancel}>
              Cancel
            </Button>
          )}
          <Button onClick={save} disabled={!selected.length || status === 'saving'}>
            {status === 'saving' ? 'Saving…' : onCancel ? 'Save changes' : 'Save languages'}
          </Button>
        </div>
      </div>
    </fieldset>
  )
}

export function CountryFilter({
  countries,
  selected,
  onChange,
}: {
  countries: Option[]
  selected: string[]
  onChange: (qids: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const chosen = countries.filter(({ qid }) => selected.includes(qid))
  const results = query.trim()
    ? search(countries, query).filter(({ qid }) => !selected.includes(qid))
    : []

  function add(qid: string) {
    onChange([...selected, qid])
    setQuery('')
    input.current?.focus()
  }

  return (
    <section className="p-4 sm:px-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="wrap-anywhere text-foreground-secondary">
          {open
            ? 'Filter by country'
            : chosen.length
              ? chosen.map((c) => c.label).join(', ')
              : 'Worldwide'}
        </h2>
        <Button
          variant="secondary"
          size="small"
          className="shrink-0"
          aria-expanded={open}
          onClick={() => {
            setOpen(!open)
            setQuery('')
          }}
        >
          {open ? 'Done' : chosen.length ? 'Change countries' : 'Filter by country'}
        </Button>
      </div>
      {open && (
        <div className="mt-2 space-y-3">
          <p className="text-sm text-foreground-tertiary">
            Only show politicians with citizenship in one of these countries.
          </p>
          <Input
            ref={input}
            type="search"
            aria-label="Search countries"
            placeholder="Search countries…"
            autoComplete="off"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && results.length === 1) add(results[0].qid)
            }}
          />
          {query.trim() && (
            <div className="max-h-48 overflow-y-auto rounded-md border border-border">
              {results.map(({ qid, label }) => (
                <button
                  key={qid}
                  className="flex min-h-11 w-full cursor-pointer items-center justify-between px-3 text-start hover:bg-surface-hover"
                  onClick={() => add(qid)}
                >
                  {label} <span aria-hidden="true">+</span>
                </button>
              ))}
              {!results.length && (
                <p className="p-3 text-sm text-foreground-tertiary">No matching countries to add</p>
              )}
            </div>
          )}
          {chosen.map(({ qid, label }) => (
            <div key={qid} className="flex items-center justify-between">
              {label}
              <Button
                variant="secondary"
                size="small"
                aria-label={`Remove ${label}`}
                onClick={() => onChange(selected.filter((id) => id !== qid))}
              >
                Remove
              </Button>
            </div>
          ))}
          {chosen.length > 1 && (
            <Button variant="secondary" size="small" onClick={() => onChange([])}>
              Clear all
            </Button>
          )}
        </div>
      )}
    </section>
  )
}
