import { getSettings } from '@/lib/api-auth'
import { TutorialContent } from './TutorialContent'

export default async function TutorialPage() {
  const settings = await getSettings()
  return <TutorialContent tutorialCompleted={settings.tutorial_completed} />
}
