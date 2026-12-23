const ONE_YEAR_SECONDS = 60 * 60 * 24 * 365

// === Generic cookie utilities (client-side) ===

export function setCookie(name: string, value: string, maxAgeSeconds = ONE_YEAR_SECONDS): void {
  if (typeof document === 'undefined') return
  document.cookie = `${name}=${value}; Max-Age=${maxAgeSeconds}; Path=/; SameSite=Lax`
}

// === Filter cookies ===

export const LEGACY_LANGUAGES_COOKIE = 'poliloom_filter_languages'
export const FILTER_COUNTRIES_COOKIE = 'poliloom_filter_countries'

export function serializeFilterCookieValue(qids: string[]): string {
  return encodeURIComponent(qids.join(','))
}

export function deserializeFilterCookieValue(raw: string | undefined): string[] {
  if (!raw) return []
  try {
    const decoded = decodeURIComponent(raw)
    if (!decoded) return []
    return decoded.split(',').filter((v) => /^Q\d+$/.test(v))
  } catch {
    return []
  }
}

export function writeFilterCookie(name: string, qids: string[]): void {
  setCookie(name, serializeFilterCookieValue(qids))
}

// === Theme cookies ===

export const THEME_COOKIE = 'poliloom_theme'
export type Theme = 'light' | 'dark'

export function deserializeThemeCookieValue(raw: string | undefined): Theme | null {
  return raw === 'light' || raw === 'dark' ? raw : null
}

export function writeThemeCookie(theme: Theme): void {
  setCookie(THEME_COOKIE, theme)
}
