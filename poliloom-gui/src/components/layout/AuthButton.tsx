'use client'

import { useSession, signOut, signIn } from 'next-auth/react'
import { Button } from '@/components/ui/Button'

export function AuthButton() {
  const { status } = useSession()

  if (status === 'authenticated') {
    return (
      <Button onClick={() => signOut({ callbackUrl: '/login' })} variant="quiet" size="small">
        Sign out
      </Button>
    )
  }

  if (status === 'unauthenticated') {
    return (
      <Button
        onClick={() => signIn('wikimedia', { callbackUrl: '/' })}
        variant="quiet"
        size="small"
      >
        Sign in
      </Button>
    )
  }

  return null
}
