import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useEffect, useRef } from 'react'
import { AuthButton } from './AuthButton'
import { DecisionCountButton } from './DecisionCountButton'
import { ThemeToggle } from './ThemeToggle'

export function MobileMenu({ publicPage }: { publicPage?: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const pathname = usePathname()

  useEffect(() => {
    // A hidden modal still makes the rest of the page inert. Let CSS own the breakpoint.
    function closeOnDesktop() {
      const menu = dialog.current
      if (menu?.open && !menu.checkVisibility()) menu.close()
    }
    window.addEventListener('resize', closeOnDesktop)
    return () => window.removeEventListener('resize', closeOnDesktop)
  }, [])

  function close() {
    dialog.current?.close()
  }

  return (
    <>
      <button
        className="button button-quiet size-11 shrink-0 p-0 lg:hidden"
        aria-label="Open menu"
        aria-haspopup="dialog"
        onClick={() => dialog.current?.showModal()}
      >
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
      <dialog
        ref={dialog}
        aria-label="Menu"
        closedby="any"
        className="ms-auto me-0 h-dvh max-h-none w-80 max-w-5/6 overscroll-contain bg-surface p-4 text-foreground lg:hidden"
      >
        <div className="flex items-center justify-between ps-4">
          <h2>Menu</h2>
          <button className="button button-quiet min-h-11" aria-label="Close menu" onClick={close}>
            Close
          </button>
        </div>
        <nav aria-label="Main" className="mt-4 grid gap-3 *:min-h-11 *:justify-between">
          {!publicPage && (
            <>
              <Link
                className={`button ${pathname === '/' ? 'button-secondary' : 'button-quiet'}`}
                href="/"
                aria-current={pathname === '/' ? 'page' : undefined}
                onNavigate={close}
              >
                Home
              </Link>
              <DecisionCountButton current={pathname === '/stats'} onNavigate={close} />
            </>
          )}
          <ThemeToggle />
          <AuthButton />
        </nav>
      </dialog>
    </>
  )
}
