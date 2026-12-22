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

function click(name: string | RegExp, index = 0) {
  fireEvent.click(screen.getAllByRole('button', { name })[index])
}

function startPractice() {
  click("Let's Go")
  click('Got It')
  click("Let's do it")
}

function finishBirthDates() {
  click(/Discard/)
  click(/Accept/, 1)
  click('Check Answers')
  click('Continue')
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

  it('guides a first review and a mixed review across sources without submitting decisions', async () => {
    render(<TutorialContent />)
    expect(screen.getByText('Welcome to PoliLoom!')).toBeInTheDocument()
    click("Let's Go")
    expect(screen.getByText('Would I make this change on Wikidata?')).toBeInTheDocument()
    click('Got It')
    expect(screen.getByText('Give It a Try')).toBeInTheDocument()
    expect(screen.getByText(/Nothing you do in this tutorial/)).toBeInTheDocument()
    click("Let's do it")
    const heading = screen.getByRole('heading', { name: 'Jane Doe' })
    expect(within(heading).queryByRole('link')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add Source' })).not.toBeInTheDocument()
    expect(screen.getAllByText('Proposed addition')).toHaveLength(2)
    expect(screen.getByText('Not recorded')).toBeInTheDocument()
    expect(screen.getByText('March 15, 1975')).toBeInTheDocument()
    expect(screen.getByText('June 8, 1952')).toBeInTheDocument()
    expect(screen.getByTitle('Source')).toHaveAttribute(
      'src',
      '/api/tutorial-pages/tutorial-page-1/html',
    )
    finishBirthDates()

    expect(screen.getByText('Your Turn')).toBeInTheDocument()
    click("Let's do it")
    expect(
      screen.getByRole('group', { name: 'Proposed start date January 2020' }),
    ).toBeInTheDocument()
    expect(screen.getByText('Minister of Education')).toBeInTheDocument()
    expect(screen.getByText('Proposed reference')).toBeInTheDocument()
    expect(screen.getByText('View source to decide')).toBeInTheDocument()
    click(/Accept/)
    click(/Discard/, 1)
    expect(screen.getByRole('button', { name: 'Check Answers' })).toBeDisabled()
    click('View')
    expect(screen.getByTitle('Source')).toHaveAttribute(
      'src',
      '/api/tutorial-pages/tutorial-page-2/html',
    )
    click(/Accept/)
    click('Check Answers')
    expect(screen.getByText(/being a member of the Education Committee/)).toBeInTheDocument()
    expect(mockSettingsPatch).not.toHaveBeenCalled()
    click('Continue')
    expect(screen.getByText('A Few Things to Remember')).toBeInTheDocument()

    expect(screen.getByText(/submitted using your Wikidata account/)).toBeInTheDocument()
    expect(screen.getByText(/removes the suggestion from review for everyone/)).toBeInTheDocument()
    expect(screen.getByText(/Leave it undecided/)).toBeInTheDocument()
    click('Got It!')
    expect(screen.getByText("You're Ready!")).toBeInTheDocument()
    expect(mockSettingsPatch).toHaveBeenCalledExactlyOnceWith({ tutorial_completed: true })
    expect(mockFetch).not.toHaveBeenCalled()
    click('Start Reviewing')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockFetch).toHaveBeenCalledExactlyOnceWith('/api/politicians/claim', { method: 'POST' })
  })

  it('shows feedback separately and starts a fresh exercise on retry', () => {
    render(<TutorialContent />)
    startPractice()
    click(/Accept/)
    expect(screen.getByRole('button', { name: 'Check Answers' })).toBeDisabled()
    click(/Accept/, 1)
    click('Check Answers')
    expect(screen.getByText('Not Quite Right')).toBeInTheDocument()
    expect(screen.getByText(/Whose name comes just before/)).toBeInTheDocument()
    expect(screen.queryByTitle('Source')).not.toBeInTheDocument()
    click('Try Again')
    expect(screen.getByRole('button', { name: 'Check Answers' })).toBeDisabled()
    finishBirthDates()
    expect(screen.getByText('Your Turn')).toBeInTheDocument()
  })

  it('keeps instructions off the review screen and returns to them with Go Back', () => {
    render(<TutorialContent />)
    startPractice()
    expect(screen.queryByText(/Meet Jane Doe/)).not.toBeInTheDocument()
    click('Go Back')
    expect(screen.getByText(/Meet Jane Doe/)).toBeInTheDocument()
    expect(mockSettingsPatch).not.toHaveBeenCalled()
  })

  it.each(['welcome', 'exercise'])('marks completion when skipping from the %s', async (from) => {
    render(<TutorialContent />)
    if (from === 'exercise') startPractice()
    click('Skip Tutorial')
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/politician/Q12345'))
    expect(mockSettingsPatch).toHaveBeenCalledExactlyOnceWith({ tutorial_completed: true })
  })

  it('allows practice but sends a restricted reviewer to setup instead of claiming work', () => {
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
    expect(screen.getByRole('button', { name: 'Check Answers' })).toBeDisabled()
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
          const html = readFileSync(`src/app/(app)/tutorial/pages/${source.id}.html`, 'utf8')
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
