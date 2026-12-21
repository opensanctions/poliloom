import type { SourceResponse, SourceStatus } from '@/types'

type SourceOutcome = Pick<SourceResponse, 'status' | 'http_status_code'>

const failureDescriptions: Record<Exclude<SourceStatus, 'processing' | 'done'>, string> = {
  fetch_error: 'Could not load page',
  invalid_content: 'No readable content',
  browser_error: 'Browser error',
  enrichment_error: 'Enrichment failed',
  internal_error: 'Internal error',
}

export function formatSourceFailure({ status, http_status_code: code }: SourceOutcome) {
  if (status === 'processing' || status === 'done') return null
  const description = failureDescriptions[status]
  return code == null || code < 400 ? description : `${description} (HTTP ${code})`
}

export function isProcessingInterruption({ status, http_status_code: code }: SourceOutcome) {
  switch (status) {
    case 'browser_error':
    case 'enrichment_error':
    case 'internal_error':
      return true
    case 'fetch_error':
      return code === 408 || code === 429 || (code != null && code >= 500 && code < 600)
    default:
      return false
  }
}
