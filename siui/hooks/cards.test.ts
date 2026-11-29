// How a card behaves around its answer, tried on the hooks themselves
// (`claude plugin test siui`): a question typed in place of an answer, Stop,
// the review before a world is closed, an answer left in the inbox by an
// earlier showing, cards switched to the chat while one waits on the board,
// two sessions of one project, and what a decision is charged.

import { expect, test } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { markOf } from './board'
import { clearCostTarget, setCostTarget, settleCost } from './cost'
import type { GameRecord } from './record'

const ROOT = '/proj'
const RECORD = `${ROOT}/.claude/decisions.json`
const RUN = `/home/t/.cache/siui/proj-${markOf(ROOT)}`
const CARD_FILE = `${RUN}/card.json`
const INBOX = `${RUN}/inbox-answer.json`
const NOW = 1_800_000_000_000

type Ran = { exitCode: number; stdout: string }
type How = {
  /** What the person answers in the chat's dialog, in turn; null dismisses it. */
  answers?: Array<string | null>
  /** The board's page is open: its liveness mark is fresh. */
  boardOpen?: boolean
  /** The other session of the project is at work with the board: its own beat is fresh. */
  beating?: boolean
  /** board/wait.py, as the test wants it to end. */
  wait?: (args: readonly string[], files: Map<string, string>) => Ran
}

/** A host in memory. Returns what was asked in the chat's dialog and what the card file held while it was asked. */
function host(on: On, files: Map<string, string>, how: How = {}): { asked: string[]; shownWhileAsked: string[]; waits: string[][] } {
  const asked: string[] = []
  const shownWhileAsked: string[] = []
  const waits: string[][] = []
  const answers = [...(how.answers ?? ['Yes'])]
  if (how.boardOpen) files.set(`${RUN}/alive`, '')
  // The other session renews a beat of its own, by its id.
  if (how.beating) files.set(`${RUN}/session-another-session`, String(NOW))
  on('session.root', () => ({ value: ROOT }))
  on('session.id', () => ({ value: 'this-session' }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/t' : undefined }))
  on('fs.exists', (_, e) => ({ value: files.has(e.path) }))
  on('fs.read', (_, e) => {
    const text = files.get(e.path)
    if (text === undefined) throw new Error('no such file')

    return { value: text }
  })
  on('fs.write', (_, e) => {
    files.set(e.path, e.text)

    return { value: undefined }
  })
  on('fs.stat', (_, e) => {
    if (!files.has(e.path)) throw new Error('no such file')

    return { value: { kind: 'file', size: 0, mtimeMs: NOW - 1_000 } } as never
  })
  on('clock.sleep', () => ({ value: undefined }))
  on('clock.now', () => ({ value: NOW }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', () => ({ value: undefined }))
  on('tool.call', (_, e) => {
    if (e.tool !== 'AskUserQuestion') return { deny: `no tool ${String(e.tool)} in this test` }
    const questions = (e as unknown as { questions: Array<{ question: string }> }).questions
    asked.push(questions[0]?.question ?? '')
    shownWhileAsked.push(files.get(CARD_FILE) ?? '')
    const answer = answers.length > 1 ? answers.shift() : answers[0]
    if (answer === null || answer === undefined) return { deny: 'dismissed' }

    return { result: { questions, answers: { [questions[0]?.question ?? '']: answer } } } as never
  })
  on('process.run', (_, e) => {
    const done = (ran: Ran) => ({ value: { ...ran, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } })
    const argv = [...e.argv]
    if (argv.includes('-c')) return done({ exitCode: 0, stdout: '3\n' })
    const wait = argv.findIndex(one => one.endsWith('wait.py'))
    if (wait >= 0) {
      waits.push(argv.slice(wait + 1))

      return done(how.wait ? how.wait(argv.slice(wait + 1), files) : { exitCode: 4, stdout: '' })
    }
    const at = argv.findIndex(one => one.endsWith('launch.py'))
    if (at < 0) return done({ exitCode: 1, stdout: '' })
    const [verb = '', ...rest] = argv.slice(at + 1)
    if (verb === 'folder') return done({ exitCode: 0, stdout: '' })
    if (verb === 'remove') {
      for (const path of rest) files.delete(path)

      return done({ exitCode: 0, stdout: '' })
    }
    if (verb === 'record') {
      const [, path = '', baseFile = '', mineFile = ''] = rest
      files.set(path, files.get(mineFile) ?? '')
      files.delete(baseFile)
      files.delete(mineFile)

      return done({ exitCode: 0, stdout: '{"ok": true}\n' })
    }

    return done({ exitCode: 1, stdout: '' })
  })

  return { asked, shownWhileAsked, waits }
}

function record(): string {
  return JSON.stringify({
    format: 1,
    runs: [
      {
        id: 'proj/world-1',
        target: 'proj',
        pack: 'ad-hoc',
        world: 1,
        startedAt: '2026-11-29',
        finishedAt: null,
        levels: { '1-1': 'open' },
        decisions: [{ level: '1-1', id: 'name', title: 'Name', answer: 'Demo', isOther: false, at: '2026-11-29T09:00:00.000Z', sources: [] }],
      },
    ],
    events: [],
  })
}

type Held = { runs: Array<{ finishedAt: string | null; boss?: { level: string; answer: string }; decisions: Array<{ id: string; answer: string; cost?: number }> }> }
const held = (files: Map<string, string>) => JSON.parse(files.get(RECORD) ?? '{}') as Held
const answersOf = (files: Map<string, string>) => held(files).runs[0]?.decisions.map(one => `${one.id}=${one.answer}`)
const said = (made: { result?: unknown }) => JSON.parse(String(made.result)) as Record<string, unknown>
const told = (made: { context?: readonly string[] }) => (made.context ?? []).join(' ')

const CARD = { tool: 'mcp__siui__card', world: 1, level: '1-1', id: 'stack', title: 'The stack', short: 'Which one', options: [{ label: 'Yes' }, { label: 'No' }] } as const
const BOSS = { tool: 'mcp__siui__card', kind: 'boss', world: 1, level: '1-2', levelTitle: 'Boss', id: 'review', title: 'Review', short: 'Apply it', options: [{ label: 'Apply' }, { label: 'Change something' }] } as const

test('a question typed in place of an answer is not recorded as one', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['What does No cost us?'] })

  const made = await $.tool.call(CARD)

  expect(said(made)).toEqual({ id: 'stack', level: '1-1', question: 'What does No cost us?' })
  expect(told(made)).toContain('asked a question in place of an answer')
  expect(told(made)).not.toContain('Present the next card')
  expect(answersOf(files)).toEqual(['name=Demo'])
  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
})

test('words of their own that are no question are the answer', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Rust, but only for the worker'] })

  const made = await $.tool.call(CARD)

  expect(said(made)).toEqual(expect.objectContaining({ answer: 'Rust, but only for the worker', isOther: true }))
  expect(answersOf(files)).toEqual(['name=Demo', 'stack=Rust, but only for the worker'])
  expect(told(made)).toContain('Present the next card')
})

test('Stop on an info card ends the turn instead of calling for the next card', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Stop'] })

  const made = await $.tool.call({ ...CARD, kind: 'info', id: 'facts', options: [{ label: 'OK' }] })

  expect(said(made)).toEqual(expect.objectContaining({ answer: 'Stop' }))
  expect(told(made)).toContain('The user chose Stop')
  expect(told(made)).not.toContain('Present the next card')
})

test('a world is closed only after its review was answered, and a card answered after it brings the review back', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Apply', 'Yes'] })

  // No review yet: the world's plan may end in a boss level, but nobody answered one.
  const early = await $.tool.call({ tool: 'mcp__siui__done' })
  expect(said(early)).toEqual(expect.objectContaining({ closed: false, askFirst: true }))
  expect(held(files).runs[0]?.finishedAt).toBeNull()

  await $.tool.call(BOSS)
  expect(held(files).runs[0]?.boss).toEqual(expect.objectContaining({ level: '1-2', answer: 'Apply' }))

  // A card answered after the review: what was reviewed has changed.
  await $.tool.call(CARD)
  expect(held(files).runs[0]?.boss).toBeUndefined()
  const again = await $.tool.call({ tool: 'mcp__siui__done' })
  expect(said(again)).toEqual(expect.objectContaining({ askFirst: true }))

  // The person may still close it without one.
  const closed = await $.tool.call({ tool: 'mcp__siui__done', confirm: true })
  expect(Array.isArray(said(closed).lines)).toBe(true)
  expect(typeof held(files).runs[0]?.finishedAt).toBe('string')
})

test('after the review is answered the world closes at once', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Apply'] })

  await $.tool.call(BOSS)
  const closed = await $.tool.call({ tool: 'mcp__siui__done' })

  expect(said(closed).askFirst).toBeUndefined()
  expect(typeof held(files).runs[0]?.finishedAt).toBe('string')
})

test('Stop on the review is no answer to it', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Stop'] })

  await $.tool.call({ ...BOSS, options: [{ label: 'Apply' }, { label: 'Stop' }] })

  expect(held(files).runs[0]?.boss).toBeUndefined()
  expect(said(await $.tool.call({ tool: 'mcp__siui__done' }))).toEqual(expect.objectContaining({ askFirst: true }))
})

test('an answer left in the inbox by an earlier showing is not taken for this one', async ($, on) => {
  const files = new Map([[RECORD, record()], [INBOX, JSON.stringify({ id: 'stack', answer: 'No', dismiss: false, at: 1 })]])
  // The page is open; wait.py finds what the inbox holds for the card, or the page gone.
  const wait = (args: readonly string[], all: Map<string, string>): Ran => {
    try {
      const found = JSON.parse(all.get(INBOX) ?? '') as { id?: string; answer?: string }
      if (found.id === args[1] && found.answer) return { exitCode: 0, stdout: JSON.stringify({ answer: found.answer }) }
    } catch {
      // an empty inbox
    }

    return { exitCode: 4, stdout: '' }
  }
  const { waits, asked } = host(on, files, { answers: ['Yes'], boardOpen: true, wait })

  const made = await $.tool.call(CARD)

  expect(waits.length).toBe(1)
  expect(asked.length).toBe(1)
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'Yes' }))
  expect(answersOf(files)).toEqual(['name=Demo', 'stack=Yes'])
})

test('the board answers a card while its page is open', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  const { asked } = host(on, files, { boardOpen: true, wait: () => ({ exitCode: 0, stdout: '{"answer": "No"}' }) })

  const made = await $.tool.call(CARD)

  expect(asked).toEqual([])
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'No' }))
})

test('cards switched to the chat while one waits on the board: the dialog takes it, the board keeps showing it', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  // The person presses the switch on the page: wait.py ends with 6, and the switch file says on.
  const wait = (_: readonly string[], all: Map<string, string>): Ran => {
    all.set(`${RUN}/chat-first.json`, '{"on": true}')

    return { exitCode: 6, stdout: '' }
  }
  const { asked, shownWhileAsked } = host(on, files, { answers: ['No'], boardOpen: true, wait })

  const made = await $.tool.call(CARD)

  expect(asked.length).toBe(1)
  expect((JSON.parse(shownWhileAsked[0] ?? '{}') as { id?: string }).id).toBe('stack')
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'No' }))
  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
})

test('a page that went away gives the card to the chat and takes it off the board', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  const { asked, shownWhileAsked } = host(on, files, { answers: ['No'], boardOpen: true, wait: () => ({ exitCode: 4, stdout: '' }) })

  await $.tool.call(CARD)

  expect(asked.length).toBe(1)
  expect(shownWhileAsked[0]?.trim()).toBe('{}')
})

test('a card on the board carries its session, and another session of the project leaves it alone', async ($, on) => {
  const theirs = JSON.stringify({ id: 'their-card', title: 'Theirs', owner: 'another-session' })
  const files = new Map([[RECORD, record()], [CARD_FILE, theirs], [INBOX, JSON.stringify({ id: 'their-card', answer: 'Mine', at: 1 })]])
  const { asked, waits } = host(on, files, { answers: ['Yes'], boardOpen: true, beating: true })

  const made = await $.tool.call(CARD)

  // Asked in the chat, with the other session's card and its answer untouched all the while.
  expect(asked.length).toBe(1)
  expect(waits).toEqual([])
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'Yes' }))
  expect(files.get(CARD_FILE)).toBe(theirs)
  expect(files.get(INBOX)).toContain('their-card')
})

test('a card left by a session that is gone is nobody\'s: the board is used', async ($, on) => {
  // This session's own heartbeat is fresh, but the ghost's owner has no beat of its own: it is gone.
  const files = new Map([[RECORD, record()], [CARD_FILE, JSON.stringify({ id: 'ghost', title: 'Ghost', owner: 'a-session-long-gone' })], [`${RUN}/heartbeat`, String(NOW)]])
  let shown = ''
  const wait = (_: readonly string[], all: Map<string, string>): Ran => {
    shown = all.get(CARD_FILE) ?? ''

    return { exitCode: 0, stdout: '{"answer": "Yes"}' }
  }
  host(on, files, { boardOpen: true, wait })

  await $.tool.call(CARD)

  expect(JSON.parse(shown)).toEqual(expect.objectContaining({ id: 'stack', owner: 'this-session' }))
  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
})

test('two projects whose folders read the same without their letters have run folders of their own', () => {
  expect(markOf('/home/t/مشروع')).not.toBe(markOf('/home/t/проект'))
  expect(markOf('/a/b-c')).not.toBe(markOf('/a-b/c'))
  expect(markOf('/proj')).toBe(markOf('/proj'))
  expect(markOf('/proj')).toMatch(/^[0-9a-f]{10}$/)
})

/** The one call the cost module makes on the engine, answered from a figure the test moves. */
function ledger(usd: () => number): EngineInterface {
  return { session: { usage: async () => ({ cost: { usd: usd() }, startedAt: 7 }) } } as unknown as EngineInterface
}

test('a decision is charged what follows it, until its world ends', async () => {
  let usd = 1
  const engine = ledger(() => usd)
  const made = JSON.parse(record()) as GameRecord
  const run = made.runs[0]
  if (!run) throw new Error('no run')
  clearCostTarget()

  expect(await settleCost(engine, made)).toBe(false) // the first reading is the baseline
  setCostTarget(run.id, '1-1', 'name')
  usd = 1.5
  expect(await settleCost(engine, made, true)).toBe(true)
  expect(run.decisions[0]?.cost).toBe(0.5)

  // The world ends: the turns after it are other work.
  run.finishedAt = '2026-11-29'
  usd = 4
  expect(await settleCost(engine, made, true)).toBe(false)
  expect(run.decisions[0]?.cost).toBe(0.5)

  // And none of it waits for the next world's first card.
  made.runs.push({ ...run, id: 'proj/world-2', world: 2, finishedAt: null, decisions: [{ ...(run.decisions[0] as GameRecord['runs'][0]['decisions'][0]), id: 'first', cost: undefined }] })
  setCostTarget('proj/world-2', '1-1', 'first')
  usd = 4.25
  expect(await settleCost(engine, made, true)).toBe(true)
  expect(made.runs[1]?.decisions[0]?.cost).toBe(0.25)
})

test('what is spent with game mode off is no decision\'s', async () => {
  let usd = 1
  const engine = ledger(() => usd)
  const made = JSON.parse(record()) as GameRecord
  clearCostTarget()
  await settleCost(engine, made)
  setCostTarget('proj/world-1', '1-1', 'name')

  clearCostTarget() // the mode goes off
  usd = 9
  setCostTarget('proj/world-1', '1-1', 'name') // and on again, a card answered
  expect(await settleCost(engine, made)).toBe(false)
  usd = 9.1
  expect(await settleCost(engine, made)).toBe(true)
  expect(made.runs[0]?.decisions[0]?.cost).toBe(0.1)
})
