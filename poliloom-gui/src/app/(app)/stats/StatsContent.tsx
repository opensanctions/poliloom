'use client'

import { useState, useMemo } from 'react'
import { HeaderedBox } from '@/components/ui/HeaderedBox'
import { Input } from '@/components/ui/Input'
import { Footer } from '@/components/ui/Footer'
import { StatsResponse, DecisionTimeseriesPoint, CountryCoverage } from '@/types'
import { best_label } from '@/lib/labels'
import { useLabelLanguages } from '@/contexts/LabelLanguageContext'

function formatDateRange(startDateStr: string): string {
  const start = new Date(startDateStr)
  const end = new Date(start)
  end.setDate(end.getDate() + 6)
  const formatOptions: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric' }
  const startFormatted = start.toLocaleDateString('en-US', formatOptions)
  const endFormatted = end.toLocaleDateString('en-US', {
    ...formatOptions,
    year: 'numeric',
  })
  return `${startFormatted} – ${endFormatted}`
}

function calculateLabelIndices(dataLength: number, maxLabels: number): number[] {
  const minPadding = Math.ceil(dataLength * 0.05)

  if (dataLength < minPadding * 2 + maxLabels) {
    return []
  }

  const availableForLabels = dataLength - minPadding * 2
  const step = Math.floor(availableForLabels / (maxLabels - 1))

  const labelSpan = (maxLabels - 1) * step

  const totalPadding = dataLength - 1 - labelSpan
  const startPadding = Math.ceil(totalPadding / 2)

  const indices: number[] = []
  for (let i = 0; i < maxLabels; i++) {
    indices.push(startPadding + i * step)
  }

  return indices
}

function DecisionsChart({ data }: { data: DecisionTimeseriesPoint[] }) {
  if (data.length === 0) {
    return <p className="text-foreground-muted text-center py-8">No decision data yet</p>
  }

  const maxTotal = Math.max(...data.map((d) => d.accepted + d.discarded), 1)

  const yAxisMax = Math.ceil(maxTotal / 50) * 50 || 50

  const maxLabels = Math.min(8, data.length)
  const labelIndices = new Set(calculateLabelIndices(data.length, maxLabels))

  const yAxisStepCount = 5
  const yAxisSteps = Array.from({ length: yAxisStepCount }, (_, i) =>
    Math.round((yAxisMax * i) / (yAxisStepCount - 1)),
  )

  return (
    <div
      className="grid group/chart aspect-[3/1]"
      style={{
        gridTemplateColumns: `auto repeat(${data.length}, 1fr)`,
        gridTemplateRows: '1fr auto',
        columnGap: '4px',
      }}
    >
      {/* Y axis labels */}
      <div
        className="flex flex-col justify-between pr-3 -mt-2 -mb-2"
        style={{ gridColumn: 1, gridRow: 1 }}
      >
        {yAxisSteps
          .slice()
          .reverse()
          .map((val) => (
            <div key={val} className="text-sm text-foreground-subtle text-right">
              {val}
            </div>
          ))}
      </div>

      {/* Horizontal grid lines */}
      <div
        className="flex flex-col justify-between pointer-events-none border-l border-border ml-2"
        style={{ gridColumn: `2 / -1`, gridRow: 1 }}
      >
        {yAxisSteps.map((val) => (
          <div key={val} className="border-t border-border -ml-2" />
        ))}
      </div>

      {/* Bars */}
      {data.map((point, index) => {
        const total = point.accepted + point.discarded
        const heightPercent = (total / yAxisMax) * 100
        const discardedPercent = total > 0 ? (point.discarded / total) * 100 : 0

        return (
          <div
            key={point.date}
            className="flex flex-col justify-end group relative"
            style={{ gridColumn: index + 2, gridRow: 1 }}
          >
            {/* Tooltip */}
            <div
              className="absolute left-1/2 -translate-x-1/2 mb-2 px-3 py-2.5 bg-surface border border-border text-sm rounded-lg whitespace-nowrap opacity-0 group-hover:opacity-100 pointer-events-none transition-opacity z-50"
              style={{ bottom: `${heightPercent}%` }}
            >
              <div className="font-semibold text-foreground mb-1.5">
                {formatDateRange(point.date)}
              </div>
              <div className="flex items-center gap-2 text-foreground-tertiary">
                <span className="w-2.5 h-2.5 bg-success-bright rounded-sm" />
                <span>{point.accepted} accepted</span>
              </div>
              <div className="flex items-center gap-2 text-foreground-tertiary">
                <span className="w-2.5 h-2.5 bg-danger-bright rounded-sm" />
                <span>{point.discarded} discarded</span>
              </div>
              {/* Arrow */}
              <div className="absolute top-full left-1/2 -translate-x-1/2 border-[6px] border-transparent border-t-border" />
              <div className="absolute top-full left-1/2 -translate-x-1/2 -mt-px border-[6px] border-transparent border-t-surface" />
            </div>
            <div
              className="w-full flex flex-col rounded-t-sm overflow-hidden group-hover/chart:opacity-50 group-hover:!opacity-100 transition-opacity"
              style={{ height: `${heightPercent}%` }}
            >
              <div className="bg-danger-bright" style={{ height: `${discardedPercent}%` }} />
              <div className="bg-success-bright flex-1" />
            </div>
          </div>
        )
      })}

      {/* X axis labels */}
      <div style={{ gridColumn: 1, gridRow: 2 }} />
      {data.map((point, index) => (
        <div
          key={point.date}
          className="flex justify-center"
          style={{ gridColumn: index + 2, gridRow: 2 }}
        >
          <div className="w-0 flex flex-col items-center">
            {labelIndices.has(index) && (
              <>
                <div className="w-px h-2 bg-border" />
                <span className="text-sm text-foreground-subtle whitespace-nowrap">
                  {new Date(point.date).toLocaleDateString('en-US', {
                    month: 'short',
                    day: 'numeric',
                    year: 'numeric',
                  })}
                </span>
              </>
            )}
          </div>
        </div>
      ))}
    </div>
  )
}

function CoverageBar({ item, label }: { item: CountryCoverage; label: string }) {
  const decidedPercent = item.total_count > 0 ? (item.decided_count / item.total_count) * 100 : 0
  const enrichedPercent = item.total_count > 0 ? (item.enriched_count / item.total_count) * 100 : 0
  const barWidth = enrichedPercent
  const countLabel = `${item.enriched_count} / ${item.total_count}`
  const percentLabel = `${item.decided_count} decided (${Math.round(decidedPercent)}%), ${item.enriched_count} enriched (${Math.round(enrichedPercent)}%)`

  const labels = (
    <>
      <span className="truncate mr-2 font-medium">{label}</span>
      <span className="absolute inset-0 flex items-center justify-center font-medium opacity-0 group-hover/bar:opacity-100 transition-opacity">
        {percentLabel}
      </span>
      <span className="whitespace-nowrap">{countLabel}</span>
    </>
  )

  return (
    <li className="py-[5px] group/bar group-hover/list:opacity-50 hover:!opacity-100 transition-opacity">
      <div className="h-7 bg-surface-hover rounded-md relative">
        {/* Gray labels (behind bar) */}
        <div className="absolute inset-0 flex items-center justify-between px-2.5 text-sm text-foreground-secondary">
          {labels}
        </div>

        {/* Bar container (clips white labels) */}
        {barWidth > 0 && (
          <div
            className={`absolute inset-y-0 left-0 flex overflow-hidden ${barWidth >= 100 ? 'rounded-md' : 'rounded-l-md'}`}
            style={{ width: `${barWidth}%` }}
          >
            {/* Decided segment (indigo) */}
            <div
              className="bg-accent h-full shrink-0"
              style={{ width: `${(decidedPercent / barWidth) * 100}%` }}
            />
            {/* Enriched segment (light indigo) */}
            <div className="bg-accent-light h-full flex-1" />

            {/* White labels (sized to parent width, clipped by bar) */}
            <div
              aria-hidden="true"
              className="absolute inset-y-0 left-0 flex items-center justify-between px-2.5 text-sm text-white"
              style={{ width: `${(100 / barWidth) * 100}%` }}
            >
              {labels}
            </div>
          </div>
        )}
      </div>
    </li>
  )
}

type SortOrder = 'label' | 'total' | 'enriched' | 'decided'

function coverageLabel(item: CountryCoverage, labelLanguages: string[]): string {
  return best_label(item.terms, labelLanguages, item.wikidata_id ?? 'No citizenship')
}

function CountryCoverageList({ data }: { data: CountryCoverage[] }) {
  const [searchQuery, setSearchQuery] = useState('')
  const [sortOrder, setSortOrder] = useState<SortOrder>('total')
  const labelLanguages = useLabelLanguages()

  const filteredAndSortedData = useMemo(() => {
    const filtered = searchQuery
      ? data.filter((item) =>
          coverageLabel(item, labelLanguages).toLowerCase().includes(searchQuery.toLowerCase()),
        )
      : data

    return [...filtered].sort((a, b) => {
      switch (sortOrder) {
        case 'label':
          return coverageLabel(a, labelLanguages).localeCompare(coverageLabel(b, labelLanguages))
        case 'enriched':
          return b.enriched_count - a.enriched_count
        case 'decided':
          return b.decided_count - a.decided_count
        case 'total':
        default:
          return b.total_count - a.total_count
      }
    })
  }, [data, searchQuery, sortOrder, labelLanguages])

  if (data.length === 0) {
    return <p className="text-foreground-muted text-center py-8">No coverage data yet</p>
  }

  return (
    <div>
      <div className="flex gap-3 mb-4">
        <Input
          type="text"
          placeholder="Search countries..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="flex-1"
          autoComplete="off"
        />
        <select
          aria-label="Sort countries"
          className="px-3 py-2 border border-border-strong rounded-md focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent text-foreground bg-surface dark:scheme-dark"
          value={sortOrder}
          onChange={(event) => setSortOrder(event.target.value as SortOrder)}
        >
          <option value="total">Sort by total politicians</option>
          <option value="enriched">Sort by enriched</option>
          <option value="decided">Sort by decided</option>
          <option value="label">Sort alphabetically</option>
        </select>
      </div>

      {filteredAndSortedData.length === 0 ? (
        <p className="text-foreground-muted text-center py-8">No countries match your search</p>
      ) : (
        <ul className="group/list">
          {filteredAndSortedData.map((item) => (
            <CoverageBar
              key={item.wikidata_id ?? 'without-citizenship'}
              item={item}
              label={coverageLabel(item, labelLanguages)}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

export function StatsContent({ stats }: { stats: StatsResponse }) {
  return (
    <main className="min-h-0 overflow-y-auto flex flex-col">
      <div className="flex-1 max-w-6xl mx-auto px-6 pt-12 w-full">
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-foreground mb-4">Community Stats</h1>
          <p className="text-lg text-foreground-tertiary">
            Track decision progress and coverage across countries.
          </p>
        </div>

        <div className="space-y-6">
          <HeaderedBox
            title="Decisions Over Time"
            description="Community decisions by week"
            icon="⏱️"
            legend={[
              { color: 'bg-success-bright', label: 'Accepted' },
              { color: 'bg-danger-bright', label: 'Discarded' },
            ]}
          >
            <DecisionsChart data={stats.decisions_timeseries} />
          </HeaderedBox>

          <HeaderedBox
            title="Coverage by Country"
            description={`Politicians with decisions in the last ${stats.cooldown_days} days`}
            icon="🌍"
            legend={[
              { color: 'bg-accent', label: 'Decided' },
              { color: 'bg-accent-light', label: 'Enriched' },
            ]}
          >
            <CountryCoverageList data={stats.country_coverage} />
          </HeaderedBox>
        </div>
      </div>

      <Footer />
    </main>
  )
}
