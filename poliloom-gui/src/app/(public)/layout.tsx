import { Page } from '@/components/layout/Page'

export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return <Page publicPage>{children}</Page>
}
