import { fireEvent, render, screen } from '@testing-library/react'
import { readThemeCookie, THEME_COOKIE } from '@/lib/cookies'
import { ThemeToggle } from './ThemeToggle'

afterEach(() => {
  document.cookie = `${THEME_COOKIE}=; Max-Age=0; Path=/`
  document.documentElement.className = ''
  vi.unstubAllGlobals()
})

it('follows the system theme until the reviewer chooses a theme, then persists that choice', () => {
  const preference = new EventTarget()
  vi.stubGlobal('matchMedia', () => preference)
  const switchToDark = () =>
    preference.dispatchEvent(Object.assign(new Event('change'), { matches: true }))
  render(<ThemeToggle />)

  switchToDark()
  expect(document.documentElement).toHaveClass('dark')
  expect(readThemeCookie()).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Toggle theme' }))
  expect(readThemeCookie()).toBe('light')
  switchToDark()
  expect(document.documentElement).toHaveClass('light')
  expect(document.documentElement).not.toHaveClass('dark')
})
