import type { ReactNode } from 'react'
import { Header } from './Header'

interface PageProps {
  children: ReactNode
  toolbar?: ReactNode
  publicPage?: boolean
}

export function Page({ children, toolbar, publicPage }: PageProps) {
  return (
    <div className="grid h-dvh grid-cols-1 grid-rows-[auto_minmax(0,1fr)]">
      <Header toolbar={toolbar} publicPage={publicPage} />
      <main className="flex flex-col overflow-y-auto">{children}</main>
    </div>
  )
}

interface PageContentProps {
  title: string
  emoji?: string
  wide?: boolean
  children?: ReactNode
}

export function PageContent({ title, emoji, wide, children }: PageContentProps) {
  return (
    <div className="grow px-4 py-6 sm:px-6 sm:pt-12">
      <div className={`mx-auto space-y-4 text-pretty ${wide ? 'max-w-6xl' : 'max-w-2xl'}`}>
        <header>
          {emoji && (
            <div aria-hidden="true" className="mb-5 text-6xl sm:mb-6 sm:text-7xl">
              {emoji}
            </div>
          )}
          <h1 className="text-balance wrap-anywhere">{title}</h1>
        </header>
        {children}
      </div>
    </div>
  )
}

export function PageActions({ children }: { children: ReactNode }) {
  return (
    <div className="mt-6 flex flex-wrap items-center justify-end gap-3 border-t border-border pt-6">
      {children}
    </div>
  )
}
