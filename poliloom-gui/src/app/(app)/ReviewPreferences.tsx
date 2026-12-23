import { startTransition, useState, type ReactNode } from 'react'
import { LEGACY_LANGUAGES_COOKIE, setCookie } from '@/lib/cookies'
import { SearchableChecklist, type Option } from './SearchableChecklist'

function PreferenceActions({
  count,
  empty,
  children,
}: {
  count: number
  empty: string
  children: ReactNode
}) {
  return (
    <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
      <p role="status" className="me-auto text-sm text-foreground-muted">
        {count ? `${count} selected` : empty}
      </p>
      <div className="flex gap-2">{children}</div>
    </div>
  )
}

export function LanguageSummary({
  languages,
  selected,
  onEdit,
}: {
  languages: Option[]
  selected: string[]
  onEdit: () => void
}) {
  const labels = selected.map((qid) => languages.find((l) => l.qid === qid)?.label ?? qid)
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <h2 className="text-sm text-foreground-muted">Languages you can read</h2>
        <p className="mt-1 text-lg font-semibold wrap-anywhere">
          {new Intl.ListFormat('en').format(labels)}
        </p>
      </div>
      <button
        className="button button-secondary button-small"
        aria-label="Edit languages"
        onClick={onEdit}
      >
        Edit
      </button>
    </div>
  )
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
  const [status, setStatus] = useState<'idle' | 'saving' | 'error'>('idle')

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
      <legend className="text-lg font-semibold">
        {onCancel ? 'Languages you can read' : 'What languages can you read?'}
      </legend>
      <p className="mt-1 mb-4 text-sm text-foreground-muted">
        We’ll find sources in languages you’re comfortable reading.
      </p>
      <SearchableChecklist
        name="languages"
        options={languages}
        selected={selected}
        onChange={setSelected}
      >
        {status === 'error' && (
          <p role="alert" className="mt-3 text-sm text-danger">
            Couldn’t save your languages. Please try again.
          </p>
        )}
        <PreferenceActions count={selected.length} empty="Select at least one language.">
          {onCancel && (
            <button className="button button-quiet" onClick={onCancel}>
              Cancel
            </button>
          )}
          <button className="button button-primary" onClick={save} disabled={!selected.length}>
            {status === 'saving' ? 'Saving…' : onCancel ? 'Save changes' : 'Save languages'}
          </button>
        </PreferenceActions>
      </SearchableChecklist>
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
  if (!open) {
    return (
      <div className="flex items-center justify-between gap-2 px-4 py-2 sm:px-6 text-sm text-foreground-muted">
        <p className="wrap-anywhere">
          {countries
            .filter(({ qid }) => selected.includes(qid))
            .map((c) => c.label)
            .join(', ') || 'Worldwide'}
        </p>
        <button className="button button-quiet button-small shrink-0" onClick={() => setOpen(true)}>
          {selected.length ? 'Change countries' : 'Filter by country'}
        </button>
      </div>
    )
  }

  return (
    <div className="card-section">
      <fieldset className="min-w-0">
        <legend className="text-lg font-semibold">Countries</legend>
        <p className="mt-1 mb-4 text-sm text-foreground-muted">
          Only show politicians with citizenship in one of these countries.
        </p>
        <SearchableChecklist
          name="countries"
          options={countries}
          selected={selected}
          onChange={onChange}
        >
          <PreferenceActions count={selected.length} empty="Worldwide">
            {selected.length > 0 && (
              <button className="button button-quiet" onClick={() => onChange([])}>
                Clear all
              </button>
            )}
            <button className="button button-primary" onClick={() => setOpen(false)}>
              Done
            </button>
          </PreferenceActions>
        </SearchableChecklist>
      </fieldset>
    </div>
  )
}
