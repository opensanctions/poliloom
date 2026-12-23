import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSession } from 'next-auth/react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { mockFetch, mockRouterPush, mockUseFilters, defaultFiltersContext } from '@/test/mocks'
import { passageRanges, sourceTextNodes } from '@/lib/passageRanges'
import { TutorialContent } from './TutorialContent'
import { exercises } from './tutorialData'

function click(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
}

function decide(proposal: RegExp, decision: 'Accept' | 'Discard') {
  fireEvent.click(screen.getByRole('button', { name: new RegExp(decision), description: proposal }))
}

function startPractice() {
  click("Let's go")
  click("Let's do it")
}

function checkCorrectBirthDates() {
  decide(/June 8, 1952/, 'Discard')
  decide(/March 15, 1975/, 'Accept')
  click('Check answers')
}

describe('Tutorial', () => {
  beforeEach(() => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: async () => ({ wikidata_id: 'Q12345' }),
    } as Response)
  })

  it('checks both exercises locally, saves completion, and starts live review on request', async () => {
    render(<TutorialContent tutorialCompleted={false} />)
    startPractice()
    const heading = screen.getByRole('heading', { name: 'Jane Doe' })
    expect(within(heading).queryByRole('link')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add source' })).not.toBeInTheDocument()
    expect(screen.getByTitle('Source')).toHaveAttribute('src', '/tutorial/profile.html')
    checkCorrectBirthDates()
    expect(screen.getByRole('heading', { name: 'Well done!' })).toBeInTheDocument()
    expect(screen.getByText(/belongs to her mother, Mary/)).toBeInTheDocument()
    click('Continue')
    expect(screen.getByRole('heading', { name: 'Look a little closer' })).toBeInTheDocument()

    click("Let's do it")
    expect(screen.getByText(/She was born in Springfield/)).toBeInTheDocument()
    decide(/Proposed start date January 2020/, 'Accept')
    decide(/Minister of Education/, 'Discard')
    expect(screen.getByRole('button', { name: 'Check answers' })).toBeDisabled()
    screen.getByRole('region', { name: 'Source' }).checkVisibility = () => false
    const view = screen.getByRole('button', {
      name: 'View passage',
      description: /history.springfield/,
    })
    fireEvent.click(view)
    expect(screen.getByTitle('Source')).toHaveAttribute('src', '/tutorial/biography.html')
    click('← Back')
    await waitFor(() => expect(view).toHaveFocus())
    decide(/Proposed reference/, 'Accept')
    click('Check answers')
    expect(screen.getByRole('heading', { name: 'Nicely done!' })).toBeInTheDocument()
    expect(screen.getByText(/Serving on the Education Committee/)).toBeInTheDocument()
    click('Continue')
    expect(screen.getByRole('heading', { name: 'A few things to remember' })).toBeInTheDocument()

    expect(mockFetch).not.toHaveBeenCalled()
    click('Start reviewing')
    expect(mockFetch).toHaveBeenNthCalledWith(1, '/api/settings', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tutorial_completed: true }),
    })
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
  })

  it('shows feedback separately and starts a fresh exercise on retry', () => {
    render(<TutorialContent tutorialCompleted={false} />)
    startPractice()
    decide(/June 8, 1952/, 'Accept')
    decide(/March 15, 1975/, 'Accept')
    click('Check answers')
    expect(screen.getByRole('heading', { name: 'Not quite right' })).toBeInTheDocument()
    expect(screen.getByText(/Whose name comes just before/)).toBeInTheDocument()
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    click('Try again')
    expect(screen.getByRole('button', { name: 'Check answers' })).toBeDisabled()
    checkCorrectBirthDates()
    expect(screen.getByRole('heading', { name: 'Well done!' })).toBeInTheDocument()
  })

  it('shows the quote and hint for the suggestion the reviewer missed', () => {
    render(<TutorialContent tutorialCompleted={false} />)
    startPractice()
    decide(/June 8, 1952/, 'Discard')
    decide(/March 15, 1975/, 'Discard')
    click('Check answers')
    expect(screen.getByText(/Jane Doe was born on March 15/)).toBeInTheDocument()
    expect(screen.getByText(/Whose birth/)).toBeInTheDocument()
    expect(screen.queryByText(/Mary Doe/)).not.toBeInTheDocument()
  })

  it('returns to the exercise instructions with Go back', () => {
    render(<TutorialContent tutorialCompleted={false} />)
    startPractice()
    click('Go back')
    expect(screen.getByRole('heading', { name: 'Give it a try' })).toBeInTheDocument()
    expect(mockFetch).not.toHaveBeenCalled()
  })

  it('saves completion and starts live review when skipping from the welcome screen', async () => {
    render(<TutorialContent tutorialCompleted={false} />)
    click('Skip tutorial')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockFetch).toHaveBeenCalledWith(
      '/api/settings',
      expect.objectContaining({ method: 'PATCH' }),
    )
  })

  it('waits for the completion request before claiming work, but a failed save does not block review', async () => {
    const save = Promise.withResolvers<Response>()
    mockFetch.mockReturnValueOnce(save.promise)
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    render(<TutorialContent tutorialCompleted={false} />)
    click('Skip tutorial')
    expect(screen.getByRole('button', { name: 'Skip tutorial' })).toBeDisabled()
    expect(mockFetch).toHaveBeenCalledTimes(1)
    save.resolve(new Response(null, { status: 503 }))
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(warn).toHaveBeenCalled()
  })

  it('lets a restricted reviewer finish from quotations alone and continue to setup', async () => {
    vi.mocked(useSession).mockReturnValue({
      status: 'authenticated',
      update: vi.fn(),
      data: {
        expires: '',
        wikidata: { status: 'linked', edit: true, skipCaptcha: false, blocked: false },
      },
    })
    render(<TutorialContent tutorialCompleted={false} />)
    startPractice()
    checkCorrectBirthDates()
    click('Continue')
    click("Let's do it")
    decide(/Proposed start date January 2020/, 'Accept')
    decide(/Minister of Education/, 'Discard')
    decide(/Proposed reference/, 'Accept')
    click('Check answers')
    click('Continue')
    click('Check Wikidata access')
    expect(mockFetch).toHaveBeenCalledWith(
      '/api/settings',
      expect.objectContaining({ method: 'PATCH' }),
    )
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledExactlyOnceWith('/setup'))
    expect(mockFetch).toHaveBeenCalledTimes(1)
  })

  it('returns to language setup rather than claiming work without confirmation', async () => {
    mockUseFilters.mockReturnValue({ ...defaultFiltersContext, languageQids: null })
    render(<TutorialContent tutorialCompleted />)
    click('Skip tutorial')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/'))
    expect(mockFetch).not.toHaveBeenCalled()
  })

  it('does not rewrite an existing completion', async () => {
    render(<TutorialContent tutorialCompleted />)
    click('Skip tutorial')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockFetch).toHaveBeenCalledExactlyOnceWith('/api/politicians/claim?languages=Q1860', {
      method: 'POST',
    })
  })

  it('uses quotes that can be highlighted in the corresponding practice page', () => {
    for (const { politician } of exercises) {
      for (const action of politician.actions) {
        for (const { source, passages } of action.evidence) {
          const html = readFileSync(`public/tutorial/${source.id}.html`, 'utf8')
          const page = new DOMParser().parseFromString(html, 'text/html')
          const ranges = passageRanges(sourceTextNodes(page), passages)
          expect(ranges.map((range) => range.toString().replace(/\s+/g, ' '))).toEqual(
            passages.map((p) => p.quotation),
          )
        }
      }
    }
  })
})
