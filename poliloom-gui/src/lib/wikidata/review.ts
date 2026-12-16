import type { WikidataAccount } from './account'

export type ReviewRestriction =
  'missing' | 'invalid' | 'unavailable' | 'blocked' | 'no-edit' | 'verification'

// Only the effective rights of this session count, not the consumer's grants.
export function reviewRestriction(account?: WikidataAccount): ReviewRestriction | null {
  if (account?.status !== 'linked') return account?.status ?? 'unavailable'
  if (account.blocked) return 'blocked'
  if (!account.edit) return 'no-edit'
  if (!account.skipCaptcha) return 'verification'
  return null
}

// Distinguish a refusal before forwarding from a failure in the backend.
export async function reviewPaused(response: Response) {
  if (response.status !== 403 && response.status !== 503) return false
  const body = await response.json().catch(() => null)
  return body?.code === 'review-paused'
}
