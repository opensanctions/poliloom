'use client'

import { createContext, useContext, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/Button'
import { SpinningCounter } from '@/components/ui/SpinningCounter'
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

export function DecisionCountButton() {
  const count = useContext(DecisionCount)
  return (
    <Button
      href="/stats"
      variant="secondary"
      size="small"
      title="Total accepted and rejected statements"
      aria-label={`Community stats: ${count} decisions`}
    >
      <span className="lg:hidden me-2">Stats</span>
      <SpinningCounter value={count} />
    </Button>
  )
}
