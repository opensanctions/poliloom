import { fireEvent, render, screen, within } from '@testing-library/react'
import { useSession } from 'next-auth/react'
import { mockUsePathname } from '@/test/mocks'
import { DecisionCountProvider } from './DecisionCountButton'
import { Header } from './Header'

function openMenu() {
  // jsdom doesn't implement the dialog methods.
  const dialog = screen.getByRole<HTMLDialogElement>('dialog', { hidden: true })
  dialog.showModal = () => {
    dialog.open = true
  }
  dialog.close = () => {
    dialog.open = false
  }
  fireEvent.click(screen.getByRole('button', { name: 'Open menu' }))
  return screen.getByRole('dialog', { name: 'Menu' })
}

it('offers app navigation and account actions alongside the source toolbar', () => {
  mockUsePathname.mockReturnValue('/stats')
  render(
    <DecisionCountProvider initialCount={123}>
      <Header toolbar={<button>Back</button>} />
    </DecisionCountProvider>,
  )
  const menu = within(openMenu())
  expect(menu.getByRole('link', { name: 'Home' })).toHaveAttribute('href', '/')
  const stats = menu.getByRole('link', { name: /123 decisions/ })
  expect(stats).toHaveAttribute('href', '/stats')
  expect(stats).toHaveAttribute('aria-current', 'page')
  expect(menu.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  fireEvent.click(menu.getByRole('button', { name: 'Close menu' }))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})

it('keeps public pages free of app navigation and search', () => {
  vi.mocked(useSession).mockReturnValue({ data: null, status: 'unauthenticated', update: vi.fn() })
  render(<Header publicPage />)
  const menu = within(openMenu())
  expect(menu.queryByRole('link')).not.toBeInTheDocument()
  expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  expect(menu.getByRole('button', { name: 'Toggle theme' })).toBeInTheDocument()
  expect(menu.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
})

it('closes the modal only when resizing hides the mobile menu', () => {
  render(<Header />)
  const menu = openMenu()
  menu.checkVisibility = () => true
  fireEvent.resize(window)
  expect(menu).toBeVisible()
  menu.checkVisibility = () => false
  fireEvent.resize(window)
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})
