import { screen, render, fireEvent } from '@testing-library/react'
import { terms } from '@/test/factories'
import { mockUseLabelLanguages } from '@/test/mocks'
import { StatsContent } from './StatsContent'
import type { StatsResponse } from '@/types'

const STATS: StatsResponse = {
  decisions_timeseries: [
    { date: '2024-01-01', accepted: 3, discarded: 1 },
    { date: '2024-01-08', accepted: 0, discarded: 2 },
  ],
  country_coverage: [
    {
      wikidata_id: 'Q34',
      terms: terms({ sv: 'Sverige', en: 'Sweden' }),
      decided_count: 4,
      enriched_count: 6,
      total_count: 10,
    },
    {
      wikidata_id: 'Q17',
      terms: terms({ ja: '日本' }),
      decided_count: 5,
      enriched_count: 5,
      total_count: 5,
    },
    {
      wikidata_id: null,
      terms: null,
      decided_count: 0,
      enriched_count: 1,
      total_count: 3,
    },
  ],
  cooldown_days: 30,
}

describe('StatsContent', () => {
  it('shows a message when there is no decision data', () => {
    render(<StatsContent stats={{ ...STATS, decisions_timeseries: [] }} />)

    expect(screen.getByText('No decision data yet')).toBeInTheDocument()
  })

  it('displays and filters localized country labels with fallbacks', () => {
    mockUseLabelLanguages.mockReturnValue(['sv'])

    render(<StatsContent stats={STATS} />)

    const rows = screen.getAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('Sverige')
    expect(rows[1]).toHaveTextContent('日本')
    expect(rows[2]).toHaveTextContent('No citizenship')

    fireEvent.change(screen.getByPlaceholderText('Search countries...'), {
      target: { value: 'sver' },
    })
    expect(screen.getByRole('listitem')).toHaveTextContent('Sverige')
  })

  it('sorts by total politicians by default and by decisions when selected', () => {
    render(<StatsContent stats={STATS} />)
    expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('Sweden')
    fireEvent.change(screen.getByRole('combobox', { name: 'Sort countries' }), {
      target: { value: 'decided' },
    })
    expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('日本')
  })
})
