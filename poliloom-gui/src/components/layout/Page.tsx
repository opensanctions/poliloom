import type { ReactNode } from 'react'
import { Footer } from './Footer'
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

interface ContentPageProps {
  title: string
  description: string
  wide?: boolean
  children: ReactNode
}

export function ContentPage({ title, description, wide, children }: ContentPageProps) {
  return (
    <Page>
      <div className="flex-1 px-4 pt-6 sm:px-6 sm:pt-12">
        <div className={`mx-auto flex flex-col gap-6 ${wide ? 'max-w-6xl' : 'max-w-xl'}`}>
          <header>
            <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
            <p className="mt-2 text-foreground-muted">{description}</p>
          </header>
          {children}
        </div>
      </div>
      <Footer />
    </Page>
  )
}
