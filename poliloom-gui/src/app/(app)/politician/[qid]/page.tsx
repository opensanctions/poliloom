import { notFound, redirect } from 'next/navigation'
import { fetchWithAuth, getSettings } from '@/lib/api-auth'
import { Politician } from '@/types'
import { PoliticianEvaluation } from './PoliticianEvaluation'

export default async function PoliticianPage({ params }: { params: Promise<{ qid: string }> }) {
  const { qid } = await params
  const { reading_language_qids: languageQids } = await getSettings()
  if (!languageQids) redirect('/')

  const searchParams = new URLSearchParams()
  for (const langQid of languageQids) {
    searchParams.append('languages', langQid)
  }
  const url = `${process.env.API_BASE_URL}/politicians/${qid}?${searchParams}`

  const response = await fetchWithAuth(url)
  if (response.status === 404) notFound()
  if (!response.ok) throw new Error(`Failed to fetch politician ${qid}: ${response.status}`)

  const politician: Politician = await response.json()
  return <PoliticianEvaluation key={politician.wikidata_id} politician={politician} />
}
