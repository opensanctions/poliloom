import type { ReactNode } from 'react'

export function Card({ children }: { children: ReactNode }) {
  return (
    <div className="divide-y divide-border rounded-lg border border-border bg-surface">
      {children}
    </div>
  )
}
