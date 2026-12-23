import type { ReactNode } from 'react'

interface CenteredMessageProps {
  emoji: string
  title: string
  children?: ReactNode
  actions?: ReactNode
}

export function CenteredMessage({ emoji, title, children, actions }: CenteredMessageProps) {
  return (
    <div className="m-auto w-full max-w-md space-y-6 p-5 text-center wrap-anywhere sm:p-8">
      <div aria-hidden="true" className="text-5xl">
        {emoji}
      </div>
      <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
      {children && <div className="space-y-4 text-foreground-secondary">{children}</div>}
      {actions && <div className="flex flex-col gap-3">{actions}</div>}
    </div>
  )
}
