import Image from 'next/image'
import Link from 'next/link'

export function Header({ left, right }: { left?: React.ReactNode; right?: React.ReactNode }) {
  return (
    <header className="flex justify-between items-center h-16 px-6 bg-surface shadow-sm border-b border-border sticky top-0 z-10">
      <div className="flex items-center gap-4">
        <Link href="/" className="flex items-center gap-2 text-xl font-bold text-foreground">
          <Image
            src="https://assets.opensanctions.org/images/ep/logo-icon-color.svg"
            alt="European Parliament"
            width={32}
            height={32}
            className="h-8 w-8"
            priority
          />
          PoliLoom
        </Link>
        {left}
      </div>

      <nav className="flex items-center gap-4">{right}</nav>
    </header>
  )
}
