import type { ComponentProps } from 'react'
import Link from 'next/link'

const sizes = {
  small: 'button-small',
  medium: 'px-4 py-2',
  large: 'px-6 py-3',
}

const variants = {
  primary: 'bg-accent text-white hover:bg-accent-hover',
  secondary: 'bg-accent-muted text-accent-on-muted hover:bg-accent-muted-hover',
  quiet: 'text-foreground-muted hover:bg-surface-hover hover:text-foreground',
}

type ButtonProps = {
  size?: keyof typeof sizes
  variant?: keyof typeof variants
} & ((ComponentProps<'button'> & { href?: never }) | (ComponentProps<'a'> & { href: string }))

export function Button({
  size = 'medium',
  variant = 'primary',
  className = '',
  ...props
}: ButtonProps) {
  const classes = `button ${sizes[size]} ${variants[variant]} ${className}`
  if (props.href === undefined) return <button className={classes} {...props} />
  if (props.href.startsWith('/')) return <Link className={classes} {...props} />
  return <a className={classes} target="_blank" rel="noopener noreferrer" {...props} />
}
