'use client'

import Image from 'next/image'
import Link from 'next/link'
import { useId, type ReactNode } from 'react'
import { AuthButton } from './AuthButton'
import { DecisionCountButton } from './DecisionCountButton'
import { SearchBox } from './SearchBox'
import { ThemeToggle } from './ThemeToggle'

export function Header({ toolbar, publicPage }: { toolbar?: ReactNode; publicPage?: boolean }) {
  const menuId = useId()
  return (
    <header className="relative z-10 flex items-center h-16 px-3 sm:px-6 bg-surface shadow-sm border-b border-border">
      <div className={`flex w-full items-center gap-3 sm:gap-4 ${toolbar ? 'max-lg:hidden' : ''}`}>
        <Link href="/" className="flex items-center gap-2 text-xl font-bold text-foreground">
          <Image
            src="https://assets.opensanctions.org/images/ep/logo-icon-color.svg"
            alt="European Parliament"
            width={32}
            height={32}
            className="h-8 w-8"
            priority
          />
          <span className={publicPage ? undefined : 'max-sm:sr-only'}>PoliLoom</span>
        </Link>
        {!publicPage && <SearchBox />}
        <button popoverTarget={menuId} aria-label="Menu" className="ms-auto p-2.5 lg:hidden">
          <svg
            aria-hidden="true"
            className="size-6"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth="2"
          >
            <path d="M2 5h20M2 12h20M2 19h20" />
          </svg>
        </button>
        <nav
          id={menuId}
          popover="auto"
          onClick={(event) => event.currentTarget.hidePopover()}
          className="items-center bg-surface text-foreground lg:static lg:flex lg:ms-auto lg:me-0 lg:gap-4 max-lg:open:flex max-lg:flex-col max-lg:gap-1 max-lg:inset-auto max-lg:top-16 max-lg:right-3 max-lg:p-2 max-lg:rounded-md max-lg:border max-lg:border-border max-lg:shadow-lg"
        >
          {!publicPage && <DecisionCountButton />}
          <ThemeToggle />
          <AuthButton />
        </nav>
      </div>
      {toolbar && <div className="flex w-full items-center gap-3 lg:hidden">{toolbar}</div>}
    </header>
  )
}
