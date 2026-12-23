import { ReactNode } from 'react'
import { Box } from './Box'

interface LegendItem {
  color: string
  label: string
}

interface HeaderedBoxProps {
  title: string
  description: string
  icon: string
  legend?: LegendItem[]
  children: ReactNode
}

export function HeaderedBox({ title, description, icon, legend, children }: HeaderedBoxProps) {
  return (
    <Box>
      {/* Header */}
      <div className="px-4 sm:px-6 py-4 border-b border-border-muted bg-gradient-to-r from-surface-muted to-surface dark:bg-gradient-to-l rounded-t-lg">
        <div className="flex items-center gap-3">
          <span className="text-2xl">{icon}</span>
          <div className="flex-1 min-w-0 wrap-anywhere">
            <h3 className="text-lg font-semibold text-foreground">{title}</h3>
            <div className="flex flex-wrap items-center justify-between gap-2 mt-0.5 text-sm text-foreground-tertiary">
              <p>{description}</p>
              {legend && (
                <div className="flex flex-wrap items-center gap-x-4">
                  {legend.map((item) => (
                    <div key={item.label} className="flex items-center gap-1.5">
                      <span className={`w-3 h-3 rounded-sm ${item.color}`} />
                      <span>{item.label}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="px-4 sm:px-6 py-5">{children}</div>
    </Box>
  )
}
