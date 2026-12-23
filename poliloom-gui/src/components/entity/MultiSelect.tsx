import { useState } from 'react'
import { HeaderedBox } from '@/components/ui/HeaderedBox'
import { Input } from '@/components/ui/Input'

export interface MultiSelectOption {
  value: string
  label: string
  count: number
}

interface MultiSelectProps {
  options: MultiSelectOption[]
  selected: string[]
  onChange: (selected: string[]) => void
  title: string
  description: string
  icon: string
  minimumSelections?: number
}

function normalize(text: string) {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
}

function searchOptions(options: MultiSelectOption[], term: string) {
  const query = normalize(term)
  return options
    .filter(({ label }) => normalize(label).includes(query))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
}

function suggestedOptions(options: MultiSelectOption[], selected: string[]) {
  const chosen = options.filter(({ value }) => selected.includes(value))
  const suggestions = options
    .filter(({ value, count }) => count > 0 && !selected.includes(value))
    .sort((a, b) => b.count - a.count)
    .slice(0, Math.max(0, 6 - chosen.length))
  return [...chosen, ...suggestions]
}

export function MultiSelect({
  options,
  selected,
  onChange,
  title,
  description,
  icon,
  minimumSelections = 0,
}: MultiSelectProps) {
  const [searchTerm, setSearchTerm] = useState('')

  const displayOptions = searchTerm
    ? searchOptions(options, searchTerm)
    : suggestedOptions(options, selected)

  const toggleOption = (value: string) => {
    if (selected.includes(value)) {
      onChange(selected.filter((v) => v !== value))
    } else {
      onChange([...selected, value])
    }
    setSearchTerm('')
  }

  return (
    <HeaderedBox title={title} description={description} icon={icon}>
      {/* Search */}
      <div className="mb-4">
        <Input
          aria-label={title}
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          placeholder="Start typing to search..."
          autoComplete="off"
        />
      </div>

      {/* Options as chips */}
      {displayOptions.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {displayOptions.map((option) => {
            const isSelected = selected.includes(option.value)
            const removalDisabled = isSelected && selected.length <= minimumSelections
            return (
              <button
                key={option.value}
                onClick={() => toggleOption(option.value)}
                onMouseDown={(e) => e.preventDefault()}
                aria-pressed={isSelected}
                disabled={removalDisabled}
                className={`
                    px-3 sm:px-4 py-2 wrap-anywhere rounded-md text-sm font-medium transition-all cursor-pointer
                    border disabled:cursor-not-allowed disabled:opacity-50 inline-flex items-center gap-2
                    ${
                      isSelected
                        ? 'bg-accent border-accent text-accent-on-solid hover:bg-accent-hover hover:border-accent-hover'
                        : 'bg-surface border-border-strong text-foreground-secondary hover:border-accent-border-hover hover:bg-accent-muted'
                    }
                  `}
              >
                <span>{option.label}</span>
                {option.count > 0 && (
                  <span
                    className={`shrink-0 text-xs font-semibold ${isSelected ? 'text-accent-on-solid-muted' : 'text-foreground-muted'}`}
                  >
                    {option.count.toLocaleString()}
                  </span>
                )}
              </button>
            )
          })}
        </div>
      ) : (
        <div className="text-sm text-foreground-muted text-center py-4">
          {searchTerm ? 'No matching options found' : 'Start typing to search'}
        </div>
      )}
    </HeaderedBox>
  )
}
