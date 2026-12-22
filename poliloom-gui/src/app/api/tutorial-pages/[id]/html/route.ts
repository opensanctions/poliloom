import { NextResponse } from 'next/server'
import { readFile } from 'fs/promises'
import { join } from 'path'
import { TUTORIAL_PAGE_IDS } from '@/app/(app)/tutorial/tutorialData'

export function generateStaticParams() {
  return TUTORIAL_PAGE_IDS.map((id) => ({ id }))
}

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id: pageId } = await params

  const filePath = join(process.cwd(), 'src/app/(app)/tutorial/pages', `${pageId}.html`)
  const htmlContent = await readFile(filePath, 'utf-8')

  return new NextResponse(htmlContent, {
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'X-Frame-Options': 'SAMEORIGIN',
      'Content-Security-Policy': "frame-ancestors 'self'",
    },
  })
}
