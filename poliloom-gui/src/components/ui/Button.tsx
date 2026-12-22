import type { ComponentProps } from 'react'
import Link from 'next/link'

const sizes = {
  small: 'px-3 py-1.5 text-sm',
  medium: 'px-4 py-2',
  large: 'px-6 py-3',
  xlarge: 'px-8 py-4',
}

const variants = {
  primary: 'bg-accent text-accent-on-solid hover:bg-accent-hover',
  secondary: 'text-foreground-tertiary hover:text-foreground-secondary',
  success: 'bg-success-muted text-success-foreground hover:bg-success-muted-hover',
  danger:
    'bg-danger-muted text-danger-foreground hover:bg-danger-muted-hover hover:text-danger-foreground-hover',
  info: 'bg-accent-muted text-accent-on-muted hover:bg-accent-muted-hover',
}

const activeVariants = {
  success: 'bg-success-foreground text-surface',
  danger: 'bg-danger-foreground text-surface',
  info: 'bg-accent text-accent-on-solid',
}

type ButtonProps = {
  size?: keyof typeof sizes
  fullWidth?: boolean
} & (
  | { variant?: 'primary' | 'secondary'; active?: never }
  | { variant: keyof typeof activeVariants; active?: boolean }
) &
  ((ComponentProps<'button'> & { href?: never }) | (ComponentProps<'a'> & { href: string }))

export function Button({
  size = 'medium',
  variant,
  active,
  fullWidth,
  className = '',
  ...props
}: ButtonProps) {
  const colors = active ? activeVariants[variant] : variants[variant ?? 'primary']
  const classes = `inline-flex items-center justify-center rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap disabled:opacity-50 disabled:cursor-not-allowed disabled:pointer-events-none ${sizes[size]} ${colors} ${fullWidth ? 'w-full' : ''} ${className}`

  if (props.href === undefined) return <button className={classes} {...props} />
  if (/^https?:\/\//.test(props.href)) {
    return <a className={classes} target="_blank" rel="noopener noreferrer" {...props} />
  }
  return <Link className={classes} {...props} />
}
