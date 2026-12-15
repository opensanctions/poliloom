import { act, fireEvent, render, screen } from '@testing-library/react'
import type { Session } from 'next-auth'
import { useSession } from 'next-auth/react'
import { expect, it, vi } from 'vitest'
import { mockRouterReplace } from '@/test/mocks'
import SetupPage from './page'

const mockUpdate = vi.fn().mockResolvedValue(null)

function mockSession(data: Session | null) {
  vi.mocked(useSession).mockReturnValue(
    data
      ? { data, status: 'authenticated', update: mockUpdate }
      : { data: null, status: 'unauthenticated', update: mockUpdate },
  )
}

const linkedSession: Session = {
  expires: '',
  wikidata: { status: 'linked', edit: false, skipCaptcha: false, blocked: true },
}

it('does not show account setup guidance or redirect while the session loads', () => {
  vi.mocked(useSession).mockReturnValue({ data: null, status: 'loading', update: mockUpdate })
  render(<SetupPage />)

  expect(screen.getByRole('heading', { name: 'Checking your Wikidata account' })).toBeVisible()
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
  expect(mockRouterReplace).not.toHaveBeenCalled()
})

it('rechecks once on returning after opening Wikidata with an existing Wikimedia account', async () => {
  const missingSession: Session = { expires: '', wikidata: { status: 'missing' } }
  mockSession(missingSession)
  const { rerender } = render(<SetupPage />)

  const link = screen.getByRole('link', { name: 'Go to Wikidata' })
  expect(link).toHaveAttribute('href', 'https://www.wikidata.org/')
  expect(screen.getByText(/signed in to your existing Wikimedia account/i)).toBeVisible()
  expect(screen.getByText(/you do not need to make an edit/i)).toBeVisible()
  fireEvent.click(link)
  rerender(<SetupPage />)
  expect(mockUpdate).not.toHaveBeenCalled()

  // SessionProvider returns a fresh object after the tab regains visibility.
  mockSession({ ...missingSession })
  rerender(<SetupPage />)
  mockSession({ ...missingSession })
  rerender(<SetupPage />)
  expect(mockUpdate).toHaveBeenCalledExactlyOnceWith({ recheckWikidata: true })
})

it('offers a retry instead of account setup when verification is unavailable', async () => {
  mockSession({ expires: '', wikidata: { status: 'unavailable' } })
  render(<SetupPage />)

  expect(screen.getByText(/could not verify your Wikidata account right now/i)).toBeVisible()
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
  expect(mockUpdate).not.toHaveBeenCalled()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
  })
  expect(mockUpdate).toHaveBeenCalledExactlyOnceWith({ recheckWikidata: true })
})

it('sends linked users home even without editing rights', () => {
  mockSession(linkedSession)
  render(<SetupPage />)

  expect(mockRouterReplace).toHaveBeenCalledWith('/')
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
})

const loginCases: { reason: string; session: Session | null }[] = [
  { reason: 'unauthenticated', session: null },
  { reason: 'invalid', session: { expires: '', wikidata: { status: 'invalid' } } },
  { reason: 'in error', session: { ...linkedSession, error: 'RefreshTokenError' } },
]

it.each(loginCases)('sends users to login when the session is $reason', ({ session }) => {
  mockSession(session)
  render(<SetupPage />)

  expect(mockRouterReplace).toHaveBeenCalledExactlyOnceWith('/login')
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
})
