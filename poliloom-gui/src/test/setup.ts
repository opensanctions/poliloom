import '@testing-library/jest-dom/vitest'
import { vi, beforeEach } from 'vitest'
import { useSession } from 'next-auth/react'
import { loadEnvConfig } from '@next/env'

loadEnvConfig(process.cwd())

// Mock next-auth/react — defaults to authenticated.
// restoreMocks only affects vi.spyOn(), not vi.fn() (https://vitest.dev/api/vi.html),
// so we use beforeEach to reset the default after each test.
vi.mock('next-auth/react', () => ({
  useSession: vi.fn(),
  SessionProvider: ({ children }: { children: React.ReactNode }) => children,
}))

// Mock @/auth
vi.mock('@/auth', () => ({
  signOut: vi.fn(),
  signIn: vi.fn(),
  auth: vi.fn(),
  handlers: { GET: vi.fn(), POST: vi.fn() },
}))

// --- CSS Custom Highlight API polyfills ---

if (typeof window !== 'undefined') {
  global.CSS = {
    highlights: new Map(),
  } as typeof CSS

  global.Highlight = class MockHighlight {
    private ranges: Range[]

    constructor(...ranges: Range[]) {
      this.ranges = ranges
    }

    get size() {
      return this.ranges.length
    }

    values() {
      return this.ranges[Symbol.iterator]()
    }
  } as unknown as typeof Highlight
}

// Neither fetch nor EventSource exist in jsdom, so vi.spyOn is not possible.
global.fetch = vi.fn()

export let mockEventSource: {
  onmessage: ((e: MessageEvent) => void) | null
  onopen: (() => void) | null
  onerror: (() => void) | null
  close: ReturnType<typeof vi.fn>
  addEventListener: ReturnType<typeof vi.fn>
  removeEventListener: ReturnType<typeof vi.fn>
}

const MockEventSource = vi.fn(function (this: typeof mockEventSource) {
  this.onmessage = null
  this.onopen = null
  this.onerror = null
  this.close = vi.fn()
  this.addEventListener = vi.fn()
  this.removeEventListener = vi.fn()
  mockEventSource = this
})
vi.stubGlobal('EventSource', MockEventSource)

// Reset vi.fn() mocks that clearMocks/restoreMocks can't reach.
beforeEach(() => {
  vi.mocked(useSession).mockReturnValue({
    data: {
      user: { name: 'Test' },
      expires: '',
      wikidata: { status: 'linked', edit: true, skipCaptcha: true, blocked: false },
    },
    status: 'authenticated',
    update: vi.fn(),
  })
})
