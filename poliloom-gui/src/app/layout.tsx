import type { Metadata } from 'next'
import { cookies } from 'next/headers'
import { THEME_COOKIE, deserializeThemeCookieValue } from '@/lib/cookies'
import './globals.css'
import { SessionProvider } from 'next-auth/react'

export const metadata: Metadata = {
  title: 'PoliLoom - Review Political Data',
  description:
    'Help build accurate, open political data. Review proposed Wikidata changes informed by Wikipedia and government sources.',
  icons: {
    icon: 'https://assets.opensanctions.org/images/ep/favicon-32.png',
    apple: 'https://assets.opensanctions.org/images/ep/logo-icon-color.png',
  },
}

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  const cookieStore = await cookies()
  const themeCookie = deserializeThemeCookieValue(cookieStore.get(THEME_COOKIE)?.value)
  const themeClass = themeCookie ?? ''

  return (
    <html lang="en" className={themeClass} suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `
              if (!document.documentElement.classList.contains('light') && !document.documentElement.classList.contains('dark')) {
                document.documentElement.classList.add(
                  window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
                );
              }
            `,
          }}
        />
      </head>
      <body className="font-sans antialiased">
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  )
}
