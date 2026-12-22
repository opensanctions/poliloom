import type { ComponentProps } from 'react'

export function Input({ className = '', ...props }: ComponentProps<'input'>) {
  return (
    <input
      className={`w-full px-3 py-2 border border-border-strong rounded-md focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent bg-surface text-foreground placeholder:text-foreground-subtle disabled:bg-surface-hover disabled:text-foreground-muted disabled:cursor-not-allowed disabled:opacity-60 aria-invalid:border-danger-subtle aria-invalid:focus:ring-danger-subtle ${className}`}
      {...props}
    />
  )
}
