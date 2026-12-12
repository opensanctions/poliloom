import { useSettings } from '@/contexts/SettingsContext'

export function useSkipTutorial() {
  const { settings, patch } = useSettings()

  return () => {
    if (settings?.tutorial_completed === false) {
      void patch({ tutorial_completed: true })
    }
  }
}
