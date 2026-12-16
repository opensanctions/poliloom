// @vitest-environment node
import { describe, expect, it, vi } from 'vitest'
import { checkWikidataAccount } from './account'

const profile = {
  sub: '123',
  registered: '20101010121212',
  grants: ['basic', 'editpage'],
  blocked: false,
  rights: ['read', 'edit', 'skipcaptcha'],
}
const user = {
  id: 987,
  centralids: { CentralAuth: 123 },
  attachedlocal: { CentralAuth: true },
  rights: ['read', 'edit', 'skipcaptcha'],
}
const mockFetch = vi.mocked(fetch)

describe('Wikidata account check', () => {
  it('uses the same bearer on Wikidata for the profile and effective rights', async () => {
    mockFetch.mockResolvedValueOnce(
      Response.json({ ...profile, registered: null, rights: undefined }),
    )
    mockFetch.mockResolvedValueOnce(
      Response.json({ query: { userinfo: { ...user, rights: ['edit'] } } }),
    )

    expect(await checkWikidataAccount('test-token', '123')).toEqual({
      status: 'linked',
      edit: true,
      skipCaptcha: false,
      blocked: false,
      grants: { basic: true, editpage: true, createeditmovepage: false },
    })
    const [first, second] = mockFetch.mock.calls
    expect(first[0]).toBe('https://www.wikidata.org/w/rest.php/oauth2/resource/profile')
    const url = new URL(String(second[0]))
    expect(url.origin + url.pathname).toBe('https://www.wikidata.org/w/api.php')
    expect(url.searchParams.get('meta')).toBe('userinfo')
    for (const [, options] of [first, second]) {
      expect(options?.headers).toMatchObject({ Authorization: 'Bearer test-token' })
      expect(options?.cache).toBe('no-store')
    }
  })

  it('recognises a linked profile without the basic read grant', async () => {
    mockFetch.mockResolvedValueOnce(Response.json({ ...profile, grants: [], rights: [] }))
    expect(await checkWikidataAccount('test-token', '123')).toEqual({
      status: 'linked',
      edit: false,
      skipCaptcha: false,
      blocked: false,
      grants: { basic: false, editpage: false, createeditmovepage: false },
    })
    expect(mockFetch).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['no local registration', { ...profile, registered: false }, 200, 'missing'],
    ['wrong identity', { ...profile, sub: '321', registered: false }, 200, 'invalid'],
    ['unauthorized', {}, 401, 'invalid'],
    ['invalid user', { errorKey: 'mwoauth-invalid-authorization-invalid-user' }, 403, 'invalid'],
    ['unexpected denial', {}, 403, 'unavailable'],
    ['server error', {}, 503, 'unavailable'],
    ['missing profile', {}, 200, 'unavailable'],
    ['malformed rights', { ...profile, rights: 'edit' }, 200, 'unavailable'],
    ['missing grants', { ...profile, grants: undefined }, 200, 'unavailable'],
  ] as const)('handles %s without guessing at permission', async (_, body, status, expected) => {
    mockFetch.mockResolvedValueOnce(Response.json(body, { status }))
    expect(await checkWikidataAccount('test-token', '123')).toEqual({ status: expected })
    expect(mockFetch).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['OAuth error', { error: { code: 'mwoauth-invalid-authorization' } }, 'invalid'],
    ['unavailable', { error: { code: 'maxlag' } }, 'unavailable'],
    ['anonymous', { query: { userinfo: { id: 0, anon: true } } }, 'invalid'],
    [
      'different account',
      { query: { userinfo: { ...user, centralids: { CentralAuth: 42 } } } },
      'invalid',
    ],
    ['missing rights', { query: { userinfo: { ...user, rights: undefined } } }, 'unavailable'],
  ] as const)('handles an incomplete profile if userinfo reports %s', async (_, body, expected) => {
    mockFetch
      .mockResolvedValueOnce(Response.json({ ...profile, rights: undefined }))
      .mockResolvedValueOnce(Response.json(body))
    expect(await checkWikidataAccount('test-token', '123')).toEqual({ status: expected })
  })
})
