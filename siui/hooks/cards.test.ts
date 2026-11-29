// How a card behaves around its answer, tried on the hooks themselves
// (`claude plugin test siui`): a question typed in place of an answer, Stop,
// the review before a world is closed, an answer left in the inbox by an
// earlier showing, cards switched to the chat while one waits on the board,
// two sessions of one project, and what a decision is charged.

import { expect, test } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { boardPaths, carryOver, isAnothersCard, leaveBoard, markOf } from './board'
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
  /** How old that beat is, in milliseconds; a second when not given. */
  beatAge?: number
  /** What the session has spent so far, in dollars, as the engine's ledger says. */
  usd?: () => number
  /** A file the host refuses to write, with an error of its own. */
  failWrite?: string
  /** The launcher's `record` ends without a word, as a program that died does. */
  launcherDies?: boolean
  /** board/wait.py, as the test wants it to end. */
  wait?: (args: readonly string[], files: Map<string, string>) => Ran
}

/** A host in memory. Returns what was asked in the chat's dialog and what the card file held while it was asked. */
function host(on: On, files: Map<string, string>, how: How = {}): { asked: string[]; shownWhileAsked: string[]; waits: string[][]; logs: string[] } {
  const asked: string[] = []
  const shownWhileAsked: string[] = []
  const waits: string[][] = []
  const logs: string[] = []
  on('ui.log', (_, e) => {
    logs.push(`${String((e as unknown as { to?: string }).to ?? 'transcript')}: ${String((e as unknown as { text: string }).text)}`)

    return { value: undefined }
  })
  const answers = [...(how.answers ?? ['Yes'])]
  if (how.boardOpen) files.set(`${RUN}/alive`, '')
  // The other session renews a beat of its own, by its id: the time it was renewed at.
  if (how.beating) files.set(`${RUN}/session-another-session`, String(NOW - (how.beatAge ?? 1_000)))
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
    if (how.failWrite !== undefined && e.path === how.failWrite) throw new TypeError('the disk said no')
    files.set(e.path, e.text)

    return { value: undefined }
  })
  on('fs.stat', (_, e) => {
    if (!files.has(e.path)) throw new Error('no such file')

    return { value: { kind: 'file', size: 0, mtimeMs: NOW - 1_000 } } as never
  })
  if (how.usd) on('session.usage', () => ({ value: { cost: { usd: how.usd?.() ?? 0 }, startedAt: 7, context: {}, rateLimits: [] } }) as never)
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
    if (verb === 'record' && how.launcherDies) return done({ exitCode: 1, stdout: '' })
    if (verb === 'record') {
      const [, path = '', baseFile = '', mineFile = ''] = rest
      files.set(path, files.get(mineFile) ?? '')
      files.delete(baseFile)
      files.delete(mineFile)

      return done({ exitCode: 0, stdout: '{"ok": true}\n' })
    }

    return done({ exitCode: 1, stdout: '' })
  })

  return { asked, shownWhileAsked, waits, logs }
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

test('"Change one" on the review, or words of the person\'s own, is not the review answered', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Change something', 'not yet, 1-1 looks wrong'] })

  await $.tool.call(BOSS)
  expect(held(files).runs[0]?.boss).toBeUndefined()
  expect(said(await $.tool.call({ tool: 'mcp__siui__done' }))).toEqual(expect.objectContaining({ askFirst: true }))
  await $.tool.call(BOSS)
  expect(held(files).runs[0]?.boss).toBeUndefined()
  expect(held(files).runs[0]?.finishedAt).toBeNull()
})

test('Stop as an option of a decision card is an answer like any other', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answers: ['Stop'] })

  const made = await $.tool.call({ ...CARD, id: 'failing-job', options: [{ label: 'Retry' }, { label: 'Stop' }] })

  expect(answersOf(files)).toEqual(['name=Demo', 'failing-job=Stop'])
  expect(told(made)).toContain('Present the next card')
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

test('the board answers a card while its page is open, and the wait keeps the session\'s beat', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  let shown = ''
  const wait = (_: readonly string[], all: Map<string, string>): Ran => {
    shown = all.get(CARD_FILE) ?? ''

    return { exitCode: 0, stdout: '{"answer": "No"}' }
  }
  const { asked, waits } = host(on, files, { boardOpen: true, wait })

  const made = await $.tool.call(CARD)

  expect(asked).toEqual([])
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'No' }))
  // On the board the card takes answers (no `inChat`), and a beat of this session's own is there with no timer running.
  expect((JSON.parse(shown) as { inChat?: boolean }).inChat).toBeUndefined()
  expect(files.has(`${RUN}/session-this-session`)).toBe(true)
  expect(waits[0]?.slice(3)).toEqual(['board', `${RUN}/session-this-session`])
})

test('a card whose session stopped beating is nobody\'s, though its beat file is still there', async ($, on) => {
  const files = new Map([[RECORD, record()], [CARD_FILE, JSON.stringify({ id: 'their-card', title: 'Theirs', owner: 'another-session' })]])
  const { waits } = host(on, files, { boardOpen: true, beating: true, beatAge: 5 * 60_000, wait: () => ({ exitCode: 0, stdout: '{"answer": "Yes"}' }) })

  await $.tool.call(CARD)

  expect(waits.length).toBe(1)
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
  expect(JSON.parse(shownWhileAsked[0] ?? '{}')).toEqual(expect.objectContaining({ id: 'stack', inChat: true }))
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'No' }))
  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
})

test('while the chat\'s dialog holds a card the board shows it as the chat\'s, whatever sent it there', async ($, on) => {
  // The page went away while the card waited on it.
  const files = new Map([[RECORD, record()]])
  const { asked, shownWhileAsked } = host(on, files, { answers: ['No'], boardOpen: true, wait: () => ({ exitCode: 4, stdout: '' }) })

  await $.tool.call(CARD)

  expect(asked.length).toBe(1)
  expect(JSON.parse(shownWhileAsked[0] ?? '{}')).toEqual(expect.objectContaining({ id: 'stack', inChat: true, owner: 'this-session' }))
  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
})

test('a card asked in the chat with no board open is marked so too, for a page opened later', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  const { shownWhileAsked, waits } = host(on, files, { answers: ['Yes'] })

  await $.tool.call(CARD)

  expect(waits).toEqual([])
  expect(JSON.parse(shownWhileAsked[0] ?? '{}')).toEqual(expect.objectContaining({ id: 'stack', inChat: true }))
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

/** What a session's start asks of the engine beyond the host above. */
function starting(on: On): void {
  on('tool.register', () => ({ value: undefined }) as never)
  on('command.register', (_, e) => ({ value: { command: (e as unknown as { name: string }).name } }) as never)
  on('store.get', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: (e as unknown as { cwd: string }).cwd }) as never)
}
const START = { cwd: '/', surface: 'desktop', isInteractive: true } as const

test('a session that starts clears what a session long gone left on the board', async ($, on) => {
  const files = new Map([
    [CARD_FILE, JSON.stringify({ id: 'ghost', title: 'Ghost', owner: 'a-session-long-gone' })],
    [INBOX, JSON.stringify({ id: 'ghost', answer: 'late', at: 1 })],
    [`${RUN}/auto.json`, '{"on": true}'],
  ])
  host(on, files)
  starting(on)

  await $.session.start(START as never)

  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
  expect(files.get(INBOX)).toBe('')
  expect((JSON.parse(files.get(`${RUN}/auto.json`) ?? '{}') as { on?: boolean }).on).toBe(false)
})

test('a session that starts leaves the card, the answer and the switches of another session at work', async ($, on) => {
  const theirs = JSON.stringify({ id: 'their-card', title: 'Theirs', owner: 'another-session' })
  const files = new Map([[CARD_FILE, theirs], [INBOX, JSON.stringify({ id: 'their-card', answer: 'Mine', at: 1 })], [`${RUN}/auto.json`, '{"on": true}']])
  host(on, files, { beating: true })
  starting(on)

  await $.session.start(START as never)

  expect(files.get(CARD_FILE)).toBe(theirs)
  expect(files.get(INBOX)).toContain('their-card')
  expect((JSON.parse(files.get(`${RUN}/auto.json`) ?? '{}') as { on?: boolean }).on).toBe(true)
})

test('two projects whose folders read the same without their letters have run folders of their own', () => {
  expect(markOf('/home/t/مشروع')).not.toBe(markOf('/home/t/проект'))
  expect(markOf('/a/b-c')).not.toBe(markOf('/a-b/c'))
  expect(markOf('/proj')).toBe(markOf('/proj'))
  expect(markOf('/proj')).toMatch(/^[0-9a-f]{10}$/)
})

test('the turn that applies a world is charged to its last decision, and a card on a closed world is charged like any other', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  let usd = 0.2
  host(on, files, { answers: ['Yes', 'Apply', 'Later', 'Yes'], usd: () => usd })
  const costOf = (id: string) => held(files).runs[0]?.decisions.find(one => one.id === id)?.cost ?? 0

  await $.tool.call(CARD) // the last decision of the world
  const before = costOf('stack')
  usd += 5 // the review, then the edits it applied
  await $.tool.call(BOSS)
  await $.tool.call({ tool: 'mcp__siui__done' })
  expect(Math.round((costOf('stack') - before) * 100) / 100).toBe(5)
  expect(typeof held(files).runs[0]?.finishedAt).toBe('string')

  // A late decision on a stage of the closed world, then the work it asked for, then another card.
  await $.tool.call({ ...CARD, id: 'late-one' })
  usd += 3
  await $.tool.call({ ...CARD, id: 'late-two' })
  expect(costOf('late-one')).toBe(3)
  expect(Math.round((costOf('stack') - before) * 100) / 100).toBe(5)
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

/** An engine of the test's own for the board's helpers: files in a map, the environment given, a launcher that says yes. */
function engine(files: Map<string, string>, env: Record<string, string>): EngineInterface {
  return {
    env: { get: async (name: string) => env[name] },
    fs: {
      exists: async (path: string) => files.has(path),
      read: async (path: string) => {
        const text = files.get(path)
        if (text === undefined) throw new Error('no such file')

        return text
      },
      write: async (path: string, text: string) => {
        files.set(path, text)
      },
    },
    process: { run: async (argv: readonly string[]) => ({ exitCode: 0, stdout: argv.includes('-c') ? '3\n' : '', stderr: '' }) },
    plugin: { root: '/plugin' },
    session: { id: async () => env.SESSION ?? 'this-session' },
    clock: { now: async () => NOW },
  } as unknown as EngineInterface
}

test('on Windows one folder has one run folder, however its path is spelled', async () => {
  const windows = engine(new Map(), { OS: 'Windows_NT', LOCALAPPDATA: 'C:\\Users\\Me\\AppData\\Local' })
  const one = await boardPaths(windows, 'C:\\Users\\Me\\Proj')
  const other = await boardPaths(windows, 'c:/users/me/proj')
  expect(one.run.slice(-10)).toBe(other.run.slice(-10))
  // Elsewhere two spellings are two folders.
  const linux = engine(new Map(), { HOME: '/home/t' })
  expect((await boardPaths(linux, '/home/t/Proj')).run.slice(-10)).not.toBe((await boardPaths(linux, '/home/t/proj')).run.slice(-10))
})

test('what was chosen in the run folder\'s old place comes along once, and never over a newer choice', async () => {
  const files = new Map<string, string>()
  const linux = engine(files, { HOME: '/home/t' })
  const paths = await boardPaths(linux, ROOT)
  expect(paths.legacy).toBe('/home/t/.cache/siui/proj')
  files.set(`${paths.legacy}/save-points.json`, '{"mode": "tracked"}')
  files.set(`${paths.legacy}/chat-first.json`, '{"on": true}')

  await carryOver(linux, paths)
  expect((JSON.parse(files.get(paths.saveMode) ?? '{}') as { mode?: string }).mode).toBe('tracked')
  expect((JSON.parse(files.get(paths.chatFirst) ?? '{}') as { on?: boolean }).on).toBe(true)

  // Chosen anew in the new place: the old answers no longer count.
  files.set(paths.saveMode, '{"mode": "all"}')
  files.set(paths.chatFirst, '{"on": false}')
  await carryOver(linux, paths)
  expect((JSON.parse(files.get(paths.saveMode) ?? '{}') as { mode?: string }).mode).toBe('all')
  expect((JSON.parse(files.get(paths.chatFirst) ?? '{}') as { on?: boolean }).on).toBe(false)

  // An old place that says nothing of use brings nothing.
  const bare = new Map([['/home/t/.cache/siui/proj/save-points.json', '{"mode": "everything"}']])
  const other = engine(bare, { HOME: '/home/t' })
  await carryOver(other, await boardPaths(other, ROOT))
  expect([...bare.keys()]).toEqual(['/home/t/.cache/siui/proj/save-points.json'])
})

test('a session that ends takes its card and its beat with it, and nothing of another session', async () => {
  const files = new Map<string, string>()
  const mine = engine(files, { HOME: '/home/t', SESSION: 'session-a' })
  const other = engine(files, { HOME: '/home/t', SESSION: 'session-b' })
  const paths = await boardPaths(mine, ROOT)
  files.set(paths.card, JSON.stringify({ id: 'stack', title: 'The stack', owner: 'session-a' }))
  files.set(`${paths.run}/session-session-a`, String(NOW - 2_000))

  // While A is at work its card is its own: B steps around it.
  expect(await isAnothersCard(other, paths)).toBe(true)
  expect(await isAnothersCard(mine, paths)).toBe(false)

  // B ends: A's card and beat stay.
  await leaveBoard(other, paths)
  expect((JSON.parse(files.get(paths.card) ?? '{}') as { id?: string }).id).toBe('stack')
  expect(await isAnothersCard(other, paths)).toBe(true)

  // A ends: its card is off the board and its beat says it is gone, at once.
  await leaveBoard(mine, paths)
  expect(files.get(paths.card)?.trim()).toBe('{}')
  expect(files.get(`${paths.run}/session-session-a`)).toBe('0')
  files.set(paths.card, JSON.stringify({ id: 'ghost', title: 'Left behind', owner: 'session-a' }))
  expect(await isAnothersCard(other, paths)).toBe(false)
})

test('whatever fails after the person answered, the answer reaches the assistant and the failure leaves a trace', async ($, on) => {
  const before = record()
  const files = new Map([[RECORD, before]])
  // The launcher dies and the plain write is refused: a failure that is not the record's own kind.
  const { logs } = host(on, files, { answers: ['Yes'], launcherDies: true, failWrite: RECORD })

  const made = await $.tool.call(CARD)

  expect(said(made)).toEqual(expect.objectContaining({ id: 'stack', answer: 'Yes', recorded: false }))
  expect(said(made).dismissed).toBeUndefined()
  expect(told(made)).toContain('The answer was NOT recorded')
  expect(told(made)).toContain('The plugin failed while recording it')
  expect(files.get(RECORD)).toBe(before)
  expect(files.get(CARD_FILE)?.trim()).toBe('{}')
  // In the debug log alone: what was being done, and the error by its name and words.
  const trace = logs.filter(one => one.includes("recording the card's answer failed"))
  expect(trace.length).toBe(1)
  expect(trace[0]).toContain('debug: siui: ')
  expect(trace[0]).toContain('fs.write')
  expect(logs.filter(one => one.startsWith('transcript:'))).toEqual([])
})

test('a board that cannot be written to does not keep a card from being asked and recorded', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  // The card's file in the run folder cannot be written at all: the board is a mirror, the chat still asks.
  const { asked, logs } = host(on, files, { answers: ['No'], failWrite: CARD_FILE })

  const made = await $.tool.call(CARD)

  expect(asked.length).toBe(1)
  expect(said(made)).toEqual(expect.objectContaining({ answer: 'No' }))
  expect(said(made).recorded).toBeUndefined()
  expect(answersOf(files)).toEqual(['name=Demo', 'stack=No'])
  expect(logs.some(one => one.includes('putting the card on the board failed'))).toBe(true)
})
