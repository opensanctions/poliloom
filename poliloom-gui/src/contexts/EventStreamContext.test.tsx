import { act, render, renderHook, screen } from '@testing-library/react'
import { useSession } from 'next-auth/react'
import { DecisionCountButton, DecisionCountProvider } from '@/components/layout/DecisionCountButton'
import { mockEventSource } from '@/test/setup'
import type { SSEEvent } from '@/types'
import { EventStreamProvider, useEventStream } from './EventStreamContext'

function send(event: SSEEvent) {
  act(() =>
    mockEventSource.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) })),
  )
}

it('does not open a stream when unauthenticated', () => {
  vi.mocked(useSession).mockReturnValue({ data: null, status: 'unauthenticated', update: vi.fn() })
  render(<EventStreamProvider>{null}</EventStreamProvider>)
  expect(EventSource).not.toHaveBeenCalled()
})

it('updates the initial decision count only for matching events and closes the stream on unmount', () => {
  const { unmount } = render(
    <DecisionCountProvider initialCount={50}>
      <DecisionCountButton />
    </DecisionCountProvider>,
    {
      wrapper: EventStreamProvider,
    },
  )
  expect(EventSource).toHaveBeenCalledExactlyOnceWith('/api/events')
  const link = screen.getByRole('link', { name: /50 decisions/ })
  expect(link).toHaveAttribute('href', '/stats')

  send({ type: 'source_status', wikidata_ids: ['Q123'], source_id: 'source-1', status: 'done' })
  expect(link).toHaveAccessibleName(/50 decisions/)
  send({ type: 'decision_count', total: 75 })
  expect(link).toHaveAccessibleName(/75 decisions/)

  unmount()
  expect(mockEventSource.close).toHaveBeenCalled()
})

it('keeps the surviving subscriber up to date without reopening the stream', () => {
  function Subscriber({ handler }: { handler: (event: SSEEvent) => void }) {
    useEventStream('decision_count', handler)
    return null
  }
  const original = vi.fn()
  const removed = vi.fn()
  const current = vi.fn()
  const { rerender } = render(
    <>
      <Subscriber handler={original} />
      <Subscriber handler={removed} />
    </>,
    { wrapper: EventStreamProvider },
  )
  const first = { type: 'decision_count', total: 5 } as const
  send(first)
  rerender(<Subscriber handler={current} />)
  const next = { type: 'decision_count', total: 6 } as const
  send(next)

  expect(original).toHaveBeenCalledExactlyOnceWith(first)
  expect(removed).toHaveBeenCalledExactlyOnceWith(first)
  expect(current).toHaveBeenCalledExactlyOnceWith(next)
  expect(mockEventSource.close).not.toHaveBeenCalled()
  expect(EventSource).toHaveBeenCalledTimes(1)
})

it('ignores malformed events', () => {
  const handler = vi.fn()
  renderHook(() => useEventStream('decision_count', handler), { wrapper: EventStreamProvider })
  mockEventSource.onmessage?.(new MessageEvent('message', { data: 'not json' }))
  expect(handler).not.toHaveBeenCalled()
})
