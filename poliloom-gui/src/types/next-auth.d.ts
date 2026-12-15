import 'next-auth'
import 'next-auth/jwt'
import type { WikidataAccount } from '@/lib/wikidata/account'

declare module 'next-auth' {
  interface Session {
    accessToken?: string
    error?: string
    wikidata?: WikidataAccount
  }
}

declare module 'next-auth/jwt' {
  interface JWT {
    access_token?: string
    refresh_token?: string
    expires_at?: number
    centralId?: string
    error?: string
    wikidata?: WikidataAccount
  }
}
