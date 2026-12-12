import { describe, it, expect, vi } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { SettingsProvider, useSettings } from './SettingsContext'
import type { UserSettings } from '@/types'

const SETTINGS: UserSettings = {
  tutorial_completed: false,
}

function mockPatchOk(returned: UserSettings) {
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: true,
    json: async () => returned,
  } as Response)
}

function mockPatchFail() {
  vi.mocked(fetch).mockResolvedValueOnce({
    ok: false,
    status: 500,
    json: async () => ({}),
  } as Response)
}

describe('SettingsContext', () => {
  it('exposes the seeded settings without fetching', () => {
    const { result } = renderHook(() => useSettings(), {
      wrapper: ({ children }) => (
        <SettingsProvider initialSettings={SETTINGS}>{children}</SettingsProvider>
      ),
    })
    expect(result.current.settings).toEqual(SETTINGS)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('exposes null when seeded with null (unauthenticated)', () => {
    const { result } = renderHook(() => useSettings(), {
      wrapper: ({ children }) => (
        <SettingsProvider initialSettings={null}>{children}</SettingsProvider>
      ),
    })
    expect(result.current.settings).toBeNull()
  })

  it('throws when used outside provider', () => {
    expect(() => renderHook(() => useSettings())).toThrow(
      'useSettings must be used within a SettingsProvider',
    )
  })

  describe('patch', () => {
    it('optimistically merges and PATCHes the flat body', async () => {
      const { result } = renderHook(() => useSettings(), {
        wrapper: ({ children }) => (
          <SettingsProvider initialSettings={SETTINGS}>{children}</SettingsProvider>
        ),
      })

      mockPatchOk({ ...SETTINGS, tutorial_completed: true })
      await act(async () => {
        await result.current.patch({ tutorial_completed: true })
      })

      expect(result.current.settings?.tutorial_completed).toBe(true)

      const [url, init] = vi.mocked(fetch).mock.calls[0]
      expect(url).toBe('/api/settings')
      expect(JSON.parse((init as RequestInit).body as string)).toEqual({
        tutorial_completed: true,
      })
    })

    it('is a no-op when seeded with null (unauthenticated)', async () => {
      const { result } = renderHook(() => useSettings(), {
        wrapper: ({ children }) => (
          <SettingsProvider initialSettings={null}>{children}</SettingsProvider>
        ),
      })

      await act(async () => {
        await result.current.patch({ tutorial_completed: true })
      })

      expect(result.current.settings).toBeNull()
      expect(fetch).not.toHaveBeenCalled()
    })

    it('keeps optimistic state on PATCH failure', async () => {
      vi.spyOn(console, 'warn').mockImplementation(() => {})

      const { result } = renderHook(() => useSettings(), {
        wrapper: ({ children }) => (
          <SettingsProvider initialSettings={SETTINGS}>{children}</SettingsProvider>
        ),
      })

      mockPatchFail()
      await act(async () => {
        await result.current.patch({ tutorial_completed: true })
      })

      // Optimistic update stays in place; user-facing error handling is TODO.
      expect(result.current.settings).toEqual({ ...SETTINGS, tutorial_completed: true })
    })

    it('replaces state with server response on success', async () => {
      const { result } = renderHook(() => useSettings(), {
        wrapper: ({ children }) => (
          <SettingsProvider initialSettings={SETTINGS}>{children}</SettingsProvider>
        ),
      })

      // Server normalizes — say it returns tutorial_completed true even though we asked false.
      mockPatchOk({ ...SETTINGS, tutorial_completed: true })
      await act(async () => {
        await result.current.patch({ tutorial_completed: false })
      })

      expect(result.current.settings).toEqual({
        ...SETTINGS,
        tutorial_completed: true,
      })
    })

    it('sends a request every time patch is called', async () => {
      const { result } = renderHook(() => useSettings(), {
        wrapper: ({ children }) => (
          <SettingsProvider initialSettings={SETTINGS}>{children}</SettingsProvider>
        ),
      })

      mockPatchOk({ ...SETTINGS, tutorial_completed: true })
      await act(async () => {
        await result.current.patch({ tutorial_completed: true })
      })

      mockPatchOk({ ...SETTINGS, tutorial_completed: false })
      await act(async () => {
        await result.current.patch({ tutorial_completed: false })
      })

      expect(fetch).toHaveBeenCalledTimes(2)
      expect(result.current.settings?.tutorial_completed).toBe(false)
    })
  })
})
