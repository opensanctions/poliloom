import { ReactNode } from 'react'

interface BoxProps {
  children: ReactNode
  className?: string
}

export function Box({ children, className = '' }: BoxProps) {
  return (
    <div
      className={`bg-surface rounded-lg shadow-sm border border-border transition-all hover:shadow-md ${className}`}
    >
      {children}
    </div>
  )
}
