import type { ReactNode } from 'react'

export function Card({ children }: { children: ReactNode }) {
  return (
    <div className="divide-y divide-border rounded-lg border border-border bg-surface *:p-4 sm:*:p-6">
      {children}
    </div>
  )
}
