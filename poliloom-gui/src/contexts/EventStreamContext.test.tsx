import { describe, it, expect, vi } from 'vitest'
import { render, renderHook, act } from '@testing-library/react'
import { useSession } from 'next-auth/react'
import { EventStreamProvider, useEventStream } from './EventStreamContext'
import { mockEventSource } from '@/test/setup'
import type { SSEEvent } from '@/types'

function wrapper({ children }: { children: React.ReactNode }) {
  return <EventStreamProvider>{children}</EventStreamProvider>
}

describe('EventStreamContext', () => {
  it('opens EventSource when authenticated', () => {
    renderHook(() => useEventStream('decision_count', vi.fn(), []), { wrapper })

    expect(EventSource).toHaveBeenCalledWith('/api/events')
  })

  it('does not open EventSource when unauthenticated', () => {
    vi.mocked(useSession).mockReturnValue({
      data: null,
      status: 'unauthenticated',
      update: vi.fn(),
    })

    renderHook(() => useEventStream('decision_count', vi.fn(), []), { wrapper })

    expect(EventSource).not.toHaveBeenCalled()
  })

  it('dispatches events to matching subscribers', () => {
    const handler = vi.fn()
    renderHook(() => useEventStream('decision_count', handler, []), { wrapper })

    const event: SSEEvent = { type: 'decision_count', total: 42 }
    act(() => {
      mockEventSource.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
    })

    expect(handler).toHaveBeenCalledWith(event)
  })

  it('does not dispatch events to non-matching subscribers', () => {
    const handler = vi.fn()
    renderHook(() => useEventStream('decision_count', handler, []), { wrapper })

    const event: SSEEvent = {
      type: 'source_status',
      politician_ids: ['politician-1'],
      source_id: 'source-1',
      status: 'done',
    }
    act(() => {
      mockEventSource.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
    })

    expect(handler).not.toHaveBeenCalled()
  })

  it('supports multiple subscribers for same event type', () => {
    const handler1 = vi.fn()
    const handler2 = vi.fn()

    renderHook(
      () => {
        useEventStream('decision_count', handler1, [])
        useEventStream('decision_count', handler2, [])
      },
      { wrapper },
    )

    const event: SSEEvent = { type: 'decision_count', total: 10 }
    act(() => {
      mockEventSource.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
    })

    expect(handler1).toHaveBeenCalledWith(event)
    expect(handler2).toHaveBeenCalledWith(event)
  })

  it('unsubscribes only the unmounted subscriber while keeping the stream open', () => {
    function Subscriber({ handler }: { handler: (event: SSEEvent) => void }) {
      useEventStream('decision_count', handler, [])
      return null
    }

    const survivor = vi.fn()
    const removed = vi.fn()
    const { rerender } = render(
      <>
        <Subscriber handler={survivor} />
        <Subscriber handler={removed} />
      </>,
      { wrapper },
    )
    const stream = mockEventSource
    const dispatch = (event: SSEEvent) => {
      act(() => {
        stream.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
      })
    }

    const firstEvent: SSEEvent = { type: 'decision_count', total: 5 }
    dispatch(firstEvent)
    expect(survivor).toHaveBeenCalledWith(firstEvent)
    expect(removed).toHaveBeenCalledWith(firstEvent)

    rerender(
      <>
        <Subscriber handler={survivor} />
      </>,
    )

    const nextEvent: SSEEvent = { type: 'decision_count', total: 6 }
    dispatch(nextEvent)
    expect(survivor.mock.calls).toEqual([[firstEvent], [nextEvent]])
    expect(removed.mock.calls).toEqual([[firstEvent]])
    expect(stream.close).not.toHaveBeenCalled()
    expect(EventSource).toHaveBeenCalledTimes(1)
  })

  it('closes EventSource on unmount', () => {
    const { unmount } = renderHook(() => useEventStream('decision_count', vi.fn(), []), {
      wrapper,
    })

    unmount()

    expect(mockEventSource.close).toHaveBeenCalled()
  })

  it('ignores malformed events', () => {
    const handler = vi.fn()
    renderHook(() => useEventStream('decision_count', handler, []), { wrapper })

    act(() => {
      mockEventSource.onmessage?.(new MessageEvent('message', { data: 'not json' }))
    })

    expect(handler).not.toHaveBeenCalled()
  })
})
