import { getLanguages, getCountries, getSettings } from '@/lib/api-auth'
import { HomeContent } from './HomeContent'

export default async function Home() {
  const [languages, countries, settings] = await Promise.all([
    getLanguages(),
    getCountries(),
    getSettings(),
  ])
  return (
    <HomeContent
      languages={languages}
      countries={countries}
      tutorialCompleted={settings.tutorial_completed}
    />
  )
}
