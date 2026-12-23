'use client'

import { useState, type SubmitEvent } from 'react'

export function AddSourceForm({ onSubmit }: { onSubmit: (url: string) => Promise<void> }) {
  const [open, setOpen] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setPending(true)
    setError(null)
    try {
      await onSubmit(String(data.get('url')))
      setOpen(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to add source')
    } finally {
      setPending(false)
    }
  }

  if (!open) {
    return (
      <button className="button button-quiet button-small" onClick={() => setOpen(true)}>
        + Add source
      </button>
    )
  }

  return (
    <form onSubmit={submit}>
      <fieldset disabled={pending} className="min-w-0 space-y-3">
        <input
          autoFocus
          className="control w-full"
          type="url"
          name="url"
          required
          aria-label="Source URL"
          placeholder="https://…"
          aria-invalid={Boolean(error)}
          onChange={() => setError(null)}
        />
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <button className="button button-primary button-small" type="submit">
            {pending ? 'Adding…' : 'Add'}
          </button>
          <button
            className="button button-quiet button-small"
            type="button"
            onClick={() => {
              setError(null)
              setOpen(false)
            }}
          >
            Cancel
          </button>
        </div>
      </fieldset>
    </form>
  )
}
