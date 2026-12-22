import { NextRequest, NextResponse } from 'next/server'
import { fetchWithAuth } from '@/lib/api-auth'

const API_BASE_URL = process.env.API_BASE_URL || 'http://localhost:8000'

export async function GET(_request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  const response = await fetchWithAuth(`${API_BASE_URL}/sources/${id}.html`)

  if (!response.ok) {
    return NextResponse.json(
      { message: `Backend request failed: ${response.statusText}` },
      { status: response.status },
    )
  }

  return new NextResponse(response.body, {
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'X-Frame-Options': 'SAMEORIGIN',
      'Content-Security-Policy':
        "frame-ancestors 'self'; sandbox allow-same-origin; script-src 'none'",
    },
  })
}
