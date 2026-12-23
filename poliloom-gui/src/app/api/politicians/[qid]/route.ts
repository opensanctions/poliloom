import { NextRequest } from 'next/server'
import { proxyToBackend } from '@/lib/api-auth'

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ qid: string }> },
) {
  const { qid } = await params
  return proxyToBackend(request, `/politicians/${qid}/actions`)
}

export async function POST(request: NextRequest, { params }: { params: Promise<{ qid: string }> }) {
  const { qid } = await params
  return proxyToBackend(request, `/politicians/${qid}/sources`)
}
