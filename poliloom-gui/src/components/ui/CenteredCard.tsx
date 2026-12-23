import { ReactNode } from 'react'

interface CenteredCardProps {
  emoji: string
  title: string
  children?: ReactNode
}

export function CenteredCard({ emoji, title, children }: CenteredCardProps) {
  return (
    <div className="m-auto text-center min-w-0 max-w-md p-5 sm:p-8 wrap-anywhere">
      <div className="text-6xl mb-6">{emoji}</div>
      <h1 className="text-3xl font-bold text-foreground mb-4">{title}</h1>
      {children && <div className="text-lg text-foreground-muted">{children}</div>}
    </div>
  )
}
