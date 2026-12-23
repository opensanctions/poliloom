'use client'

import { createContext, useContext, useState, type ReactNode } from 'react'
import Link from 'next/link'
import { SpinningCounter } from './SpinningCounter'
import { useEventStream } from '@/contexts/EventStreamContext'

const DecisionCount = createContext(0)

export function DecisionCountProvider({
  initialCount,
  children,
}: {
  initialCount: number
  children: ReactNode
}) {
  const [count, setCount] = useState(initialCount)
  useEventStream('decision_count', (event) => setCount(event.total))

  return <DecisionCount value={count}>{children}</DecisionCount>
}

export function DecisionCountButton({
  current,
  onNavigate,
}: {
  current?: boolean
  onNavigate?: () => void
}) {
  const count = useContext(DecisionCount)
  return (
    <Link
      className={`button ${current ? 'button-secondary' : 'button-quiet'}`}
      href="/stats"
      aria-current={current ? 'page' : undefined}
      onNavigate={onNavigate}
      title="Total accepted and rejected statements"
      aria-label={`Community stats: ${count} decisions`}
    >
      <span className="lg:hidden">Stats</span>
      <SpinningCounter value={count} />
    </Link>
  )
}
