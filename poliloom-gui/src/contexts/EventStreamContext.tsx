'use client'

import { createContext, useEffect, useEffectEvent, useRef, useCallback, useContext } from 'react'
import { useSession } from 'next-auth/react'
import type { SSEEvent, SSEEventType, SSEEventByType } from '@/types'

type EventHandler = (event: SSEEvent) => void

type Subscribe = (eventType: SSEEventType, handler: EventHandler) => () => void

const EventStreamContext = createContext<Subscribe | null>(null)

export function EventStreamProvider({ children }: { children: React.ReactNode }) {
  const { status } = useSession()
  const listenersRef = useRef<Map<SSEEventType, Set<EventHandler>>>(new Map())

  useEffect(() => {
    if (status !== 'authenticated') return

    const es = new EventSource('/api/events')

    es.onmessage = (e) => {
      let event: SSEEvent
      try {
        event = JSON.parse(e.data)
      } catch {
        return
      }
      listenersRef.current.get(event?.type)?.forEach((handler) => handler(event))
    }

    es.addEventListener('keepalive', () => {
      console.log('[SSE] keepalive received at', new Date().toISOString())
    })

    es.onopen = () => {
      console.log('[SSE] connection opened at', new Date().toISOString())
    }
    es.onerror = (e) => {
      console.log(
        '[SSE] connection error at',
        new Date().toISOString(),
        'readyState:',
        es.readyState,
        e,
      )
    }

    return () => es.close()
  }, [status])

  const subscribe = useCallback((eventType: SSEEventType, handler: EventHandler) => {
    const listeners = listenersRef.current
    const handlers = listeners.get(eventType) ?? new Set<EventHandler>()
    listeners.set(eventType, handlers)
    handlers.add(handler)
    return () => {
      handlers.delete(handler)
      if (!handlers.size) listeners.delete(eventType)
    }
  }, [])

  return <EventStreamContext.Provider value={subscribe}>{children}</EventStreamContext.Provider>
}

export function useEventStream<T extends SSEEventType>(
  eventType: T,
  handler: (event: SSEEventByType<T>) => void,
) {
  const subscribe = useContext(EventStreamContext)
  const onEvent = useEffectEvent(handler)

  useEffect(() => {
    return subscribe?.(eventType, (event) => onEvent(event as SSEEventByType<T>))
  }, [subscribe, eventType])
}
