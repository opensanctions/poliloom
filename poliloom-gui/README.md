# PoliLoom GUI

The web interface for reviewing proposed changes to politician data on Wikidata.

## What users do

1. **Log in** with their Wikipedia account
2. **Configure filters** — choose languages they can read and countries they're interested in
3. **Review politicians** one at a time, using quotes and sources to decide whether you'd make each proposed change on Wikidata
4. **Accept** changes you'd make, **discard** proposals that shouldn't be made, or leave proposals undecided if you're unsure

Accepted changes are submitted to Wikidata. Discarding removes a proposal from review for everyone; leaving it undecided lets someone else review it.

## Requirements

- Node.js 24+
- pnpm 11+
- PoliLoom backend running at http://localhost:8000

## Setup

```bash
pnpm install
cp .env.example .env.local
# Edit .env.local with your configuration
pnpm dev
```

Visit http://localhost:3000

See `.env.example` for configuration.

## Development

```bash
pnpm dev       # Development server with hot reload
pnpm build     # Production build
pnpm test      # Run tests
pnpm lint      # Lint code
```

## Architecture

- **Next.js 16** with App Router
- **React 19** with TypeScript
- **Tailwind CSS** for styling
- **NextAuth.js** for MediaWiki OAuth
