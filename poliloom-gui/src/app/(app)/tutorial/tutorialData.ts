import type { ReviewData } from '@/components/evaluation/EvaluationView'
import type {
  Action,
  Passage,
  RestValue,
  SourceResponse,
  Statement,
  StatementFact,
  TermMaps,
} from '@/types'

export interface Exercise {
  emoji: string
  title: string
  intro: string
  question: string
  instruction: string
  politician: ReviewData
  answers: Record<string, { accept: boolean; hint: string; feedback: string }>
  successTitle: string
  lesson: string
}

function source(id: string, url: string): SourceResponse {
  return {
    id,
    url,
    fetch_timestamp: '2024-01-15T10:00:00Z',
    status: 'done',
    language_qids: [],
  }
}

const profile = source('profile', 'https://example.parliament.gov/members/jane-doe')
const biography = source('biography', 'https://history.springfield.example/biographies/jane-doe')

const terms = (label: string): TermMaps => ({
  labels: { en: label },
  descriptions: {},
  aliases: {},
})

function date(time: string, precision: number): RestValue {
  return {
    type: 'value',
    content: {
      time: `+${time}T00:00:00Z`,
      precision,
      calendarmodel: 'http://www.wikidata.org/entity/Q1985727',
    },
  }
}

function statement(id: string, property: string, qid: string, label: string): Statement {
  return {
    id,
    document: {
      id,
      rank: 'normal',
      property: { id: property },
      value: { type: 'value', content: qid },
      qualifiers: [],
      references: [],
    },
    entity_terms: terms(label),
  }
}

// Coordinates in the two static practice pages, using the same DOM contract as archives.
function passage(
  node: number,
  start_offset: number,
  end_offset: number,
  quotation: string,
): Passage {
  return {
    id: `${node}:${start_offset}`,
    quotation,
    start_node: node,
    end_node: node,
    start_offset,
    end_offset,
  }
}

function add(id: string, after: StatementFact, quote: Passage, label?: string): Action {
  return {
    id,
    group_key: id,
    change: 'add',
    target_wikidata_statement_id: null,
    before: null,
    after,
    references_to_add: [],
    entity_terms: label ? terms(label) : null,
    evidence: [{ source: profile, passages: [quote] }],
  }
}

function birthDate(id: string, time: string, quote: Passage): Action {
  return add(id, { property: { id: 'P569' }, value: date(time, 11), qualifiers: [] }, quote)
}

function edit(
  target: Statement,
  source: SourceResponse,
  quote: Passage,
  startMonth?: string,
): Action {
  const { id, property, value, qualifiers } = target.document
  const before: StatementFact = { property, value, qualifiers }
  return {
    id: `edit-${id}`,
    group_key: id,
    change: startMonth ? 'refine' : 'reference',
    target_wikidata_statement_id: id,
    before,
    after: startMonth
      ? {
          ...before,
          qualifiers: [{ property: { id: 'P580' }, value: date(`${startMonth}-00`, 10) }],
        }
      : before,
    references_to_add: startMonth
      ? []
      : [{ parts: [{ property: { id: 'P854' }, value: { type: 'value', content: source.url } }] }],
    entity_terms: target.entity_terms,
    evidence: [{ source, passages: [quote] }],
  }
}

const member = statement('member', 'P39', 'Q1343573', 'Member of Springfield Parliament')
const birthplace = statement('birthplace', 'P19', 'Q6490542', 'Springfield')

export const exercises: Exercise[] = [
  {
    emoji: '🎯',
    title: 'Give it a try',
    intro: 'Jane Doe is a fictional politician. Her profile mentions two birth dates.',
    question: 'Was Jane born on June 8, 1952 or March 15, 1975?',
    instruction: 'Read the quotes. Accept one date and discard the other.',
    politician: {
      sources: [profile],
      statements: [],
      actions: [
        birthDate(
          'mary',
          '1952-06-08',
          passage(
            20,
            155,
            273,
            'Following in the footsteps of her mother Mary Doe (born June 8, 1952), she pursued a career in public service.',
          ),
        ),
        birthDate(
          'jane',
          '1975-03-15',
          passage(20, 9, 60, 'Jane Doe was born on March 15, 1975 in Springfield.'),
        ),
      ],
    },
    answers: {
      jane: {
        accept: true,
        hint: 'Whose birth does this sentence describe?',
        feedback: 'Jane was born on March 15, 1975.',
      },
      mary: {
        accept: false,
        hint: 'Whose name comes just before the date?',
        feedback: 'June 8, 1952 belongs to her mother, Mary.',
      },
    },
    successTitle: 'Well done!',
    lesson: 'AI can find the right date but match it to the wrong person.',
  },
  {
    emoji: '🔍',
    title: 'Look a little closer',
    intro: '“She was born in Springfield.”',
    question: 'Who is “she”?',
    instruction:
      'Review three suggestions about Jane. Choose “View passage” if you need more context.',
    politician: {
      sources: [profile, biography],
      statements: [member, birthplace],
      actions: [
        edit(
          member,
          profile,
          passage(
            22,
            84,
            168,
            'Jane Doe has been a Member of the Springfield Parliament since January 2020.',
          ),
          '2020-01',
        ),
        add(
          'minister',
          {
            property: { id: 'P39' },
            value: { type: 'value', content: 'Q4018482' },
            qualifiers: [],
          },
          passage(
            30,
            0,
            74,
            'She currently serves on the Education Committee and the Finance Committee.',
          ),
          'Minister of Education',
        ),
        edit(birthplace, biography, passage(9, 7, 35, 'She was born in Springfield.')),
      ],
    },
    answers: {
      'edit-member': {
        accept: true,
        hint: 'What does “since” tell you about Jane’s start date?',
        feedback: 'Jane joined parliament in January 2020.',
      },
      'edit-birthplace': {
        accept: true,
        hint: 'Who does the previous sentence name?',
        feedback: 'Jane’s biography confirms she was born in Springfield.',
      },
      minister: {
        accept: false,
        hint: 'Does serving on a committee make Jane a minister?',
        feedback: 'Serving on the Education Committee doesn’t make Jane a minister.',
      },
    },
    successTitle: 'Nicely done!',
    lesson: 'In the biography, the sentence before the quote tells you “she” is Jane.',
  },
]
