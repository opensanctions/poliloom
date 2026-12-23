'use client'

import Image from 'next/image'
import Link from 'next/link'
import type { ReactNode } from 'react'
import { AuthButton } from './AuthButton'
import { DecisionCountButton } from './DecisionCountButton'
import { MobileMenu } from './MobileMenu'
import { SearchBox } from './SearchBox'
import { ThemeToggle } from './ThemeToggle'

export function Header({ toolbar, publicPage }: { toolbar?: ReactNode; publicPage?: boolean }) {
  return (
    <header className="relative z-10 flex min-h-16 items-center gap-3 border-b border-border bg-surface px-4 sm:gap-4 sm:px-6">
      <div
        className={`flex min-w-0 flex-1 items-center gap-3 sm:gap-4 ${toolbar ? 'max-lg:hidden' : ''}`}
      >
        <Link
          href="/"
          className="flex shrink-0 items-center gap-2 text-xl font-bold text-foreground"
        >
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
      </div>
      {toolbar && <div className="flex min-w-0 flex-1 items-center gap-3 lg:hidden">{toolbar}</div>}
      <nav aria-label="Main" className="hidden items-center gap-4 lg:flex">
        {!publicPage && <DecisionCountButton />}
        <ThemeToggle />
        <AuthButton />
      </nav>
      <MobileMenu publicPage={publicPage} />
    </header>
  )
}
