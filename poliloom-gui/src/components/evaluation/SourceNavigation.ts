import { createContext, useContext } from 'react'
import type { Proposal, SourceSelection } from '@/lib/actions'

interface SourceNavigation {
  selection: SourceSelection | null
  viewSource: (selection: SourceSelection) => void
  highlight: (proposal: Proposal) => void
}

export const SourceNavigation = createContext<SourceNavigation | null>(null)

export function useSourceNavigation() {
  const navigation = useContext(SourceNavigation)
  if (!navigation) throw new Error('Source navigation requires an EvaluationView')
  return navigation
}
