'use client'

import { useState } from 'react'
import { Button } from '@/components/ui/Button'
import { SpinningCounter } from '@/components/ui/SpinningCounter'
import { useEventStream } from '@/contexts/EventStreamContext'

export function DecisionCountButton({ initialCount }: { initialCount: number }) {
  const [count, setCount] = useState(initialCount)
  useEventStream('decision_count', (event) => setCount(event.total))

  return (
    <Button
      href="/stats"
      variant="secondary"
      size="small"
      title="Total accepted and rejected statements"
      aria-label={`Community stats: ${count} decisions`}
    >
      <SpinningCounter value={count} />
    </Button>
  )
}
