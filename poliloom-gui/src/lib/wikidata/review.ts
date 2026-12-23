import type { WikidataAccount } from './account'

type ReviewRestriction =
  'missing' | 'invalid' | 'unavailable' | 'blocked' | 'no-edit' | 'verification'

// Only the effective rights of this session count, not the consumer's grants.
export function reviewRestriction(account?: WikidataAccount): ReviewRestriction | null {
  if (account?.status !== 'linked') return account?.status ?? 'unavailable'
  if (account.blocked) return 'blocked'
  if (!account.edit) return 'no-edit'
  if (!account.skipCaptcha) return 'verification'
  return null
}
