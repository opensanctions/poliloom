export type WikidataAccount =
  | {
      status: 'linked'
      edit: boolean
      skipCaptcha: boolean
      blocked: boolean
      // Sessions cached before v0.2.3 have no grant information until rechecked.
      grants?: { basic: boolean; editpage: boolean; createeditmovepage: boolean }
    }
  | { status: 'missing' | 'invalid' | 'unavailable' }

const profileUrl = 'https://www.wikidata.org/w/rest.php/oauth2/resource/profile'
const userInfoUrl =
  'https://www.wikidata.org/w/api.php?action=query&meta=userinfo&uiprop=rights|centralids&format=json&formatversion=2'

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string')
}

// Both APIs can return OAuth errors, including in an HTTP 200 Action API response.
function isAuthError(code: unknown) {
  return typeof code === 'string' && code.startsWith('mwoauth-invalid-authorization')
}

export async function checkWikidataAccount(
  accessToken: string,
  centralId: string,
): Promise<WikidataAccount> {
  const options: RequestInit = {
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'User-Agent': 'PoliLoom (https://github.com/opensanctions/poliloom)',
    },
    cache: 'no-store',
    redirect: 'error',
    signal: AbortSignal.timeout(10_000),
  }
  try {
    const response = await fetch(profileUrl, options)
    if (response.status === 401) return { status: 'invalid' }
    if (response.status !== 200 && response.status !== 403) return { status: 'unavailable' }
    const profile = await response.json()
    if (isAuthError(profile?.errorKey)) return { status: 'invalid' }
    if (!response.ok || typeof profile?.sub !== 'string') return { status: 'unavailable' }
    if (profile.sub !== centralId) return { status: 'invalid' }

    if (typeof profile.blocked !== 'boolean' || !isStringList(profile.grants)) {
      return { status: 'unavailable' }
    }
    // MediaWiki uses false for no local account, null for an unknown registration date.
    if (profile.registered === false) return { status: 'missing' }
    if (
      profile.registered !== null &&
      (typeof profile.registered !== 'string' || !/^\d{14}$/.test(profile.registered))
    ) {
      return { status: 'unavailable' }
    }

    // Both endpoints use MediaWiki's session-filtered getUserPermissions(). Only
    // query userinfo if the profile omitted rights and we have the basic read grant.
    const basic = profile.grants.includes('basic')
    let rights: unknown = profile.rights
    if (rights === undefined && basic) {
      const result = await fetch(userInfoUrl, options)
      if (result.status === 401) return { status: 'invalid' }
      if (!result.ok) return { status: 'unavailable' }
      const body = await result.json()
      if (isAuthError(body?.error?.code)) return { status: 'invalid' }
      const user = body?.query?.userinfo
      if (user?.anon || user?.id === 0) return { status: 'invalid' }
      if (
        body?.error ||
        !Number.isSafeInteger(user?.id) ||
        user.id < 1 ||
        !Number.isSafeInteger(user.centralids?.CentralAuth) ||
        typeof user.attachedlocal?.CentralAuth !== 'boolean'
      ) {
        return { status: 'unavailable' }
      }
      if (!user.attachedlocal.CentralAuth || String(user.centralids.CentralAuth) !== centralId) {
        return { status: 'invalid' }
      }
      rights = user.rights
    }
    if (!isStringList(rights)) return { status: 'unavailable' }
    return {
      status: 'linked',
      edit: rights.includes('edit'),
      skipCaptcha: rights.includes('skipcaptcha'),
      blocked: profile.blocked,
      grants: {
        basic,
        editpage: profile.grants.includes('editpage'),
        createeditmovepage: profile.grants.includes('createeditmovepage'),
      },
    }
  } catch {
    return { status: 'unavailable' }
  }
}
