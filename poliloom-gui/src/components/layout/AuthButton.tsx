'use client'

import { useSession, signOut, signIn } from 'next-auth/react'

export function AuthButton() {
  const { status } = useSession()

  if (status === 'loading') return null

  const signedIn = status === 'authenticated'
  return (
    <button
      className="button button-quiet button-small"
      onClick={() =>
        signedIn ? signOut({ callbackUrl: '/login' }) : signIn('wikimedia', { callbackUrl: '/' })
      }
    >
      {signedIn ? 'Sign out' : 'Sign in'}
    </button>
  )
}
