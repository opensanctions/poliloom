import { fireEvent, render, screen } from '@testing-library/react'
import { THEME_COOKIE } from '@/lib/cookies'
import { ThemeToggle } from './ThemeToggle'

afterEach(() => {
  document.cookie = `${THEME_COOKIE}=; Max-Age=0; Path=/`
  document.documentElement.className = ''
  vi.unstubAllGlobals()
})

it.each([true, false])(
  'toggles from the system preference (dark: %s), then the saved choice',
  (dark) => {
    vi.stubGlobal('matchMedia', () => ({ matches: dark }))
    render(<ThemeToggle />)
    const toggle = screen.getByRole('button', { name: 'Toggle theme' })
    expect(document.cookie).not.toContain(THEME_COOKIE)
    for (const theme of dark ? ['light', 'dark'] : ['dark', 'light']) {
      fireEvent.click(toggle)
      expect(document.documentElement).toHaveClass(theme, { exact: true })
      expect(document.cookie).toContain(`${THEME_COOKIE}=${theme}`)
    }
  },
)
