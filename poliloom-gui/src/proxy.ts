import { NextRequest, NextResponse } from 'next/server'
import { auth } from '@/auth'
import { reviewRestriction } from '@/lib/wikidata/review'
import {
  FILTER_LANGUAGES_COOKIE,
  FILTER_COUNTRIES_COOKIE,
  serializeFilterCookieValue,
} from './lib/cookies'

const ONE_YEAR_SECONDS = 60 * 60 * 24 * 365
const ACCESS_TOKEN_HEADER = 'x-access-token'

function getQidsFromParam(request: NextRequest, key: string): string[] | null {
  if (!request.nextUrl.searchParams.has(key)) {
    return null
  }
  const values = request.nextUrl.searchParams.getAll(key)
  if (values.length === 1 && values[0] === '') {
    return []
  }
  return values.filter((v) => v !== '')
}

const FILTER_PARAMS = ['languages', 'countries']

export function applyFilterCookies(request: NextRequest, response: NextResponse) {
  const languages = getQidsFromParam(request, 'languages')
  if (languages !== null) {
    response.cookies.set(FILTER_LANGUAGES_COOKIE, serializeFilterCookieValue(languages), {
      path: '/',
      sameSite: 'lax',
      maxAge: ONE_YEAR_SECONDS,
    })
  }

  const countries = getQidsFromParam(request, 'countries')
  if (countries !== null) {
    response.cookies.set(FILTER_COUNTRIES_COOKIE, serializeFilterCookieValue(countries), {
      path: '/',
      sameSite: 'lax',
      maxAge: ONE_YEAR_SECONDS,
    })
  }
}

export default auth((req) => {
  const wikidataStatus = req.auth?.wikidata?.status
  const isAuthenticated = !!req.auth && !req.auth.error && wikidataStatus !== 'invalid'
  const pathname = req.nextUrl.pathname
  const isApi = pathname.startsWith('/api/')

  // Unauthenticated: API routes get 401 JSON, pages get a redirect to /login.
  if (!isAuthenticated && pathname !== '/login') {
    if (isApi) {
      return NextResponse.json({ message: 'Not authenticated' }, { status: 401 })
    }
    const loginUrl = new URL('/login', req.nextUrl.origin)
    loginUrl.searchParams.set('redirect', req.nextUrl.pathname + req.nextUrl.search)
    const response = NextResponse.redirect(loginUrl)
    applyFilterCookies(req, response)
    return response
  }

  // Authenticated user hitting /login → bounce them home.
  if (isAuthenticated && pathname === '/login') {
    const redirect = req.nextUrl.searchParams.get('redirect') || '/'
    return NextResponse.redirect(new URL(redirect, req.nextUrl.origin))
  }

  // Even GET /politicians/{qid} claims work. Guard both the server-rendered
  // page and the API, but let linked reviewers use the tutorial and stats.
  const liveReview =
    pathname === '/' ||
    pathname.startsWith('/politician/') ||
    (pathname.startsWith('/api/politicians/') && pathname !== '/api/politicians/search')
  const restriction = reviewRestriction(req.auth?.wikidata)
  if (
    isAuthenticated &&
    pathname !== '/setup' &&
    restriction &&
    (liveReview || wikidataStatus !== 'linked')
  ) {
    if (isApi) {
      if (liveReview) {
        return NextResponse.json(
          { code: 'review-paused', message: 'Check your Wikidata account before reviewing.' },
          { status: restriction === 'unavailable' ? 503 : 403 },
        )
      }
      return wikidataStatus === 'missing'
        ? NextResponse.json({ message: 'Wikidata account required' }, { status: 403 })
        : NextResponse.json({ message: 'Wikidata verification unavailable' }, { status: 503 })
    }
    const response = NextResponse.redirect(new URL('/setup', req.nextUrl.origin))
    applyFilterCookies(req, response)
    return response
  }

  // Strip filter query params from the URL after persisting them to cookies.
  // Only for page navigations — API routes pass filter params through to handlers.
  if (!isApi && FILTER_PARAMS.some((key) => req.nextUrl.searchParams.has(key))) {
    const cleaned = new URL(req.nextUrl.toString())
    for (const key of FILTER_PARAMS) {
      cleaned.searchParams.delete(key)
    }
    const response = NextResponse.redirect(cleaned)
    applyFilterCookies(req, response)
    return response
  }

  // Strip any client-supplied access token header, then inject the one from the
  // (possibly refreshed) session. This is the only channel through which the
  // server-side token reaches downstream handlers — they never call auth() again.
  const headers = new Headers(req.headers)
  headers.delete(ACCESS_TOKEN_HEADER)
  if (isAuthenticated && req.auth?.accessToken) {
    headers.set(ACCESS_TOKEN_HEADER, req.auth.accessToken)
  }
  const response = NextResponse.next({ request: { headers } })
  applyFilterCookies(req, response)
  return response
})

export const config = {
  matcher: [
    /*
     * Match all request paths except for the ones starting with:
     * - api/auth (NextAuth's own routes manage their own auth flow)
     * - _next/static (static files)
     * - _next/image (image optimization files)
     * - favicon.ico (favicon file)
     *
     * /api/* is included so token refresh happens once per request and the
     * access token is injected as an internal header for the proxy handlers.
     */
    '/((?!api/auth|_next/static|_next/image|favicon.ico).*)',
  ],
}
