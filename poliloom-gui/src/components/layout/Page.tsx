import type { ReactNode } from 'react'
import { Footer } from '@/components/ui/Footer'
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

export function ContentPage({ children }: { children: ReactNode }) {
  return (
    <Page>
      <div className="flex-1 max-w-6xl mx-auto px-4 pt-6 sm:px-6 sm:pt-12 w-full">{children}</div>
      <Footer />
    </Page>
  )
}
