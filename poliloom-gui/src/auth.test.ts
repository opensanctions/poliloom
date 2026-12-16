// @vitest-environment node
import { expect, it, vi } from 'vitest'
import { config, handlers } from './auth'
import { encode } from 'next-auth/jwt'
import { NextRequest } from 'next/server'
import middleware from './proxy'

vi.unmock('@/auth')
vi.hoisted(() => {
  vi.stubEnv('AUTH_SECRET', 'test-auth-secret')
  vi.stubEnv('AUTH_URL', 'http://localhost:3000')
  vi.stubEnv('AUTH_TRUST_HOST', 'true')
})

const { jwt } = config.callbacks
const mockFetch = vi.mocked(fetch)
const user = { id: 'authjs-uuid' }
const signIn = {
  token: { sub: user.id },
  user,
  profile: { sub: '123' },
  account: {
    type: 'oauth' as const,
    provider: 'wikimedia',
    providerAccountId: '123',
    access_token: 'original',
    refresh_token: 'refresh',
    expires_at: Math.floor(Date.now() / 1000) + 3600,
  },
}
function mockLinked(rights: string[], grants = ['basic', 'editpage']) {
  mockFetch.mockResolvedValueOnce(
    Response.json({
      sub: '123',
      registered: '20101010121212',
      blocked: false,
      grants,
      rights,
    }),
  )
}

it('pins the Meta identity, caches the check and re-evaluates permissions on refresh', async () => {
  mockLinked(['edit', 'skipcaptcha'], ['basic', 'editpage', 'createeditmovepage', 'unrelated'])
  const token = (await jwt({ ...signIn, token: { ...signIn.token } }))!
  expect(token.wikidata).toEqual({
    status: 'linked',
    edit: true,
    skipCaptcha: true,
    blocked: false,
    grants: { basic: true, editpage: true, createeditmovepage: true },
  })
  await jwt({ token, user })
  expect(mockFetch).toHaveBeenCalledTimes(1)

  mockFetch.mockResolvedValueOnce(Response.json({ access_token: 'replacement', expires_in: 3600 }))
  mockLinked(['edit'], ['editpage'])
  const refreshed = await jwt({ token: { ...token, expires_at: 1 }, user })
  expect(refreshed?.wikidata).toEqual({
    status: 'linked',
    edit: true,
    skipCaptcha: false,
    blocked: false,
    grants: { basic: false, editpage: true, createeditmovepage: false },
  })
  expect(refreshed?.refresh_token).toBe('refresh')
  expect(mockFetch).toHaveBeenCalledTimes(3)
  expect(mockFetch.mock.calls[2][1]?.headers).toMatchObject({ Authorization: 'Bearer replacement' })
})

it('caches a timeout until Check again, ignoring client-supplied identity and permissions', async () => {
  mockFetch.mockRejectedValueOnce(new DOMException('timeout', 'TimeoutError'))
  const token = (await jwt({ ...signIn, token: { ...signIn.token } }))!
  expect(token.wikidata).toEqual({ status: 'unavailable' })
  await jwt({ token, user })
  expect(mockFetch).toHaveBeenCalledTimes(1)

  mockLinked(['skipcaptcha'])
  const checked = await jwt({
    token,
    user,
    trigger: 'update',
    session: {
      recheckWikidata: true,
      centralId: '333',
      access_token: 'other',
      wikidata: { status: 'linked', edit: true },
    },
  })
  expect(checked?.wikidata).toEqual({
    status: 'linked',
    edit: false,
    skipCaptcha: true,
    blocked: false,
    grants: { basic: true, editpage: true, createeditmovepage: false },
  })
  expect(checked?.access_token).toBe('original')
})

it('does not keep previous rights or credentials when a refresh fails', async () => {
  mockFetch.mockResolvedValueOnce(Response.json({ error: 'invalid_grant' }, { status: 400 }))
  const refreshed = await jwt({
    user,
    token: {
      centralId: '123',
      expires_at: 1,
      access_token: 'old',
      refresh_token: 'refresh',
      wikidata: { status: 'linked', edit: true, skipCaptcha: true, blocked: false },
    },
  })
  expect(refreshed).toEqual({ error: 'RefreshAccessTokenError' })
  expect(mockFetch).toHaveBeenCalledTimes(1)
})

it('does not trust a legacy cookie without an independent Meta ID', async () => {
  expect(
    await jwt({
      user,
      token: {
        access_token: 'old',
        expires_at: signIn.account.expires_at,
        hasWikidataAccount: true,
      },
    }),
  ).toBeNull()
  expect(mockFetch).not.toHaveBeenCalled()
})

it('keeps bearer credentials out of the browser session while forwarding them to the API', async () => {
  const salt = 'authjs.session-token'
  const token = {
    centralId: '123',
    name: 'Private profile',
    email: 'test@example.org',
    access_token: 'server-only',
    refresh_token: 'private-refresh',
    expires_at: signIn.account.expires_at,
    wikidata: {
      status: 'linked' as const,
      edit: true,
      skipCaptcha: false,
      blocked: false,
      grants: { basic: true, editpage: true, createeditmovepage: true },
    },
  }
  const cookie = `${salt}=${await encode({ token, salt, secret: 'test-auth-secret' })}`
  const headers = { cookie, host: 'localhost:3000', 'x-forwarded-proto': 'http' }
  const response = await handlers.GET(
    new NextRequest('http://localhost:3000/api/auth/session', { headers }),
  )
  expect(await response.json()).toEqual({
    expires: expect.any(String),
    wikidata: token.wikidata,
  })
  const forward = await (middleware as unknown as (req: NextRequest) => Promise<Response>)(
    new NextRequest('http://localhost:3000/api/stats', { headers }),
  )
  expect(forward.headers.get('x-middleware-request-x-access-token')).toBe('server-only')
  expect(mockFetch).not.toHaveBeenCalled()
})
