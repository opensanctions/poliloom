import NextAuth from 'next-auth'
import type { NextAuthConfig } from 'next-auth'
import type { JWT } from 'next-auth/jwt'
import Wikimedia from 'next-auth/providers/wikimedia'
import { checkWikidataAccount } from '@/lib/wikidata/account'

async function refreshAccessToken(token: JWT): Promise<JWT> {
  const failed = { error: 'RefreshAccessTokenError' }
  if (!token.refresh_token) return failed

  try {
    const response = await fetch('https://meta.wikimedia.org/w/rest.php/oauth2/access_token', {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(10_000),
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        client_id: process.env.MEDIAWIKI_OAUTH_CLIENT_ID!,
        client_secret: process.env.MEDIAWIKI_OAUTH_CLIENT_SECRET!,
        grant_type: 'refresh_token',
        refresh_token: token.refresh_token,
      }),
    })

    if (!response.ok) return failed
    const refreshedTokens = await response.json()
    if (
      typeof refreshedTokens.access_token !== 'string' ||
      !refreshedTokens.access_token ||
      !Number.isFinite(refreshedTokens.expires_in) ||
      refreshedTokens.expires_in <= 0
    ) {
      return failed
    }

    return {
      ...token,
      access_token: refreshedTokens.access_token,
      expires_at: Math.floor(Date.now() / 1000) + refreshedTokens.expires_in,
      refresh_token: refreshedTokens.refresh_token ?? token.refresh_token,
      wikidata: undefined,
    }
  } catch {
    return failed
  }
}

export const config = {
  providers: [
    Wikimedia({
      clientId: process.env.MEDIAWIKI_OAUTH_CLIENT_ID!,
      clientSecret: process.env.MEDIAWIKI_OAUTH_CLIENT_SECRET!,
      client: {
        token_endpoint_auth_method: 'client_secret_post',
      },
    }),
  ],
  pages: {
    signIn: '/login',
    error: '/login',
  },
  callbacks: {
    async jwt({ token, account, profile, trigger, session }) {
      if (account) {
        // Meta's profile sub is the central Wikimedia ID; Auth.js token.sub is not.
        token.centralId = profile?.sub ?? undefined
        token.access_token = account.access_token
        token.refresh_token = account.refresh_token
        token.expires_at = account.expires_at
        token.wikidata = undefined
      }
      if (token.error) return token
      // Older cookies have no independent Meta identity. Require a fresh sign-in.
      if (
        typeof token.centralId !== 'string' ||
        !/^[1-9]\d*$/.test(token.centralId) ||
        !token.expires_at
      ) {
        return null
      }
      const centralId = token.centralId
      if (Date.now() >= token.expires_at * 1000) {
        token = await refreshAccessToken(token)
        if (token.error) return token
      }
      if (!token.access_token) return null
      if (!token.wikidata || (trigger === 'update' && session?.recheckWikidata === true)) {
        token.wikidata = await checkWikidataAccount(token.access_token, centralId)
      }
      return token
    },
    session({ session, token }) {
      return { expires: session.expires, error: token.error, wikidata: token.wikidata }
    },
    async redirect({ url, baseUrl }) {
      if (url.startsWith('/')) return `${baseUrl}${url}`
      else if (new URL(url).origin === baseUrl) return url
      return baseUrl
    },
  },
} satisfies NextAuthConfig

export const { handlers, signIn, signOut } = NextAuth(config)

// Only the server-side proxy needs the bearer. Never return it from /api/auth/session.
export const { auth } = NextAuth({
  ...config,
  callbacks: {
    ...config.callbacks,
    session(params) {
      const session = config.callbacks.session(params)
      const accessToken =
        session.wikidata?.status === 'linked' ? params.token.access_token : undefined
      return { ...session, user: {}, accessToken }
    },
  },
})
