import { startTransition, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/Button'
import { LEGACY_LANGUAGES_COOKIE, setCookie } from '@/lib/cookies'
import { SearchableChecklist, type Option } from './SearchableChecklist'

export function PreferenceSummary({
  name,
  value,
  onEdit,
}: {
  name: 'languages' | 'countries'
  value: string
  onEdit: () => void
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <h2 className="font-semibold">
          {name === 'languages' ? 'Languages you can read' : 'Countries'}
        </h2>
        <p className="mt-1 wrap-anywhere text-foreground-secondary">{value}</p>
      </div>
      <Button variant="secondary" size="small" aria-label={`Edit ${name}`} onClick={onEdit}>
        Edit
      </Button>
    </div>
  )
}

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
        {!onCancel && initial.length > 0
          ? 'Check our suggestions and add any other languages you can read.'
          : 'Select all the languages you can read to help us find sources for you.'}
      </p>
      <SearchableChecklist
        name="languages"
        options={languages}
        selected={selected}
        onChange={setSelected}
      />
      {status === 'error' && (
        <p role="alert" className="mt-3 text-sm text-danger">
          Couldn’t save your languages. Please try again.
        </p>
      )}
      <PreferenceActions count={selected.length} empty="Select at least one language.">
        {onCancel && (
          <Button variant="quiet" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button onClick={save} disabled={!selected.length || status === 'saving'}>
          {status === 'saving' ? 'Saving…' : onCancel ? 'Save changes' : 'Save languages'}
        </Button>
      </PreferenceActions>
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
      <PreferenceSummary
        name="countries"
        value={
          countries
            .filter(({ qid }) => selected.includes(qid))
            .map((c) => c.label)
            .join(', ') || 'Worldwide'
        }
        onEdit={() => setOpen(true)}
      />
    )
  }

  return (
    <div>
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
        />
        <PreferenceActions count={selected.length} empty="Worldwide">
          {selected.length > 0 && (
            <Button variant="quiet" onClick={() => onChange([])}>
              Clear all
            </Button>
          )}
          <Button onClick={() => setOpen(false)}>Done</Button>
        </PreferenceActions>
      </fieldset>
    </div>
  )
}
