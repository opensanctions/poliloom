import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useSession } from 'next-auth/react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import {
  defaultSettingsContext,
  mockFetch,
  mockRouterPush,
  mockSettingsPatch,
  mockUseSettings,
} from '@/test/mocks'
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
  click("Let's Go")
  click('Got It')
  click("Let's do it")
}

function checkCorrectBirthDates() {
  decide(/June 8, 1952/, 'Discard')
  decide(/March 15, 1975/, 'Accept')
  click('Check Answers')
}

describe('Tutorial', () => {
  beforeEach(() => {
    mockUseSettings.mockReturnValue({
      ...defaultSettingsContext,
      settings: { tutorial_completed: false },
    })
    mockFetch.mockResolvedValue({
      ok: true,
      json: async () => ({ wikidata_id: 'Q12345' }),
    } as Response)
  })

  it('checks both exercises locally, saves completion, and starts live review on request', async () => {
    render(<TutorialContent />)
    startPractice()
    const heading = screen.getByRole('heading', { name: 'Jane Doe' })
    expect(within(heading).queryByRole('link')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add Source' })).not.toBeInTheDocument()
    expect(screen.getByTitle('Source')).toHaveAttribute('src', '/tutorial/profile.html')
    checkCorrectBirthDates()
    expect(screen.getByRole('heading', { name: 'Well Done!' })).toBeInTheDocument()
    click('Continue')

    click("Let's do it")
    decide(/Proposed start date January 2020/, 'Accept')
    decide(/Minister of Education/, 'Discard')
    expect(screen.getByRole('button', { name: 'Check Answers' })).toBeDisabled()
    click('View')
    expect(screen.getByTitle('Source')).toHaveAttribute('src', '/tutorial/biography.html')
    decide(/Proposed reference/, 'Accept')
    click('Check Answers')
    expect(screen.getByRole('heading', { name: 'Nicely Done!' })).toBeInTheDocument()
    click('Continue')

    expect(mockSettingsPatch).not.toHaveBeenCalled()
    click('Got It!')
    expect(mockSettingsPatch).toHaveBeenCalledExactlyOnceWith({ tutorial_completed: true })
    expect(mockFetch).not.toHaveBeenCalled()
    click('Start Reviewing')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
  })

  it('shows feedback separately and starts a fresh exercise on retry', () => {
    render(<TutorialContent />)
    startPractice()
    decide(/June 8, 1952/, 'Accept')
    decide(/March 15, 1975/, 'Accept')
    click('Check Answers')
    expect(screen.getByRole('heading', { name: 'Not Quite Right' })).toBeInTheDocument()
    expect(screen.getByText(/Whose name comes just before/)).toBeInTheDocument()
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    click('Try Again')
    expect(screen.getByRole('button', { name: 'Check Answers' })).toBeDisabled()
    checkCorrectBirthDates()
    expect(screen.getByRole('heading', { name: 'Well Done!' })).toBeInTheDocument()
  })

  it('returns to the exercise instructions with Go Back', () => {
    render(<TutorialContent />)
    startPractice()
    click('Go Back')
    expect(screen.getByRole('heading', { name: 'Give It a Try' })).toBeInTheDocument()
    expect(mockSettingsPatch).not.toHaveBeenCalled()
  })

  it('saves completion and starts live review when skipping from the welcome screen', async () => {
    render(<TutorialContent />)
    click('Skip Tutorial')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockSettingsPatch).toHaveBeenCalledExactlyOnceWith({ tutorial_completed: true })
  })

  it('saves completion and sends a restricted reviewer to setup when skipping an exercise', () => {
    vi.mocked(useSession).mockReturnValue({
      status: 'authenticated',
      update: vi.fn(),
      data: {
        expires: '',
        wikidata: { status: 'linked', edit: true, skipCaptcha: false, blocked: false },
      },
    })
    render(<TutorialContent />)
    startPractice()
    click('Skip Tutorial')
    expect(mockSettingsPatch).toHaveBeenCalledExactlyOnceWith({ tutorial_completed: true })
    expect(mockRouterPush).toHaveBeenCalledExactlyOnceWith('/setup')
    expect(mockFetch).not.toHaveBeenCalled()
  })

  it('does not rewrite an existing completion', async () => {
    mockUseSettings.mockReturnValue(defaultSettingsContext)
    render(<TutorialContent />)
    click('Skip Tutorial')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockSettingsPatch).not.toHaveBeenCalled()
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
