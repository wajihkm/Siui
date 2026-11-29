// The record between the plugin and the board, tried on the hooks themselves:
// `claude plugin test siui` runs this against the engine. The host is a small
// stand-in held in memory: files, and a launcher that answers as
// board/launch.py does, so a test can break the record's file, hold the lock,
// or take Python away. The merge itself is Python's and is tried there
// (tests/test_record_file.py); here the stand-in writes what the plugin holds.

import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { markOf } from './board'

const ROOT = '/proj'
const RECORD = `${ROOT}/.claude/decisions.json`
// The run folder: the path's readable part, then a mark of the whole path.
const RUN = `/home/t/.cache/siui/proj-${markOf(ROOT)}`
const ABSENT = '{"ok": false, "why": "unreadable", "error": "it is not valid JSON"}\n'

type Ran = { exitCode: number; stdout: string }
/** A launcher of the test's own for one verb; undefined leaves the verb to the stand-in. */
type Launcher = (verb: string, args: readonly string[], files: Map<string, string>) => Ran | undefined

type Decision = { level: string; id: string; title: string; answer: string; via?: string; notes?: Array<{ text: string }>; queued?: boolean; why?: string }
type Held = { runs: Array<{ id: string; world: number; decisions: Decision[]; levels: Record<string, string> }>; events: Array<{ id: string; title: string }> }

/** What board/launch.py's `record` does, without the merge: the two files handed in are read and removed, a file that is no record is refused, what the plugin holds is written. */
function recordVerb(args: readonly string[], files: Map<string, string>): Ran {
  const [, path = '', baseFile = '', mineFile = ''] = args
  const mine = files.get(mineFile) ?? ''
  files.delete(baseFile)
  files.delete(mineFile)
  const disk = files.get(path)
  if (disk !== undefined && disk.trim() !== '') {
    try {
      if (!Array.isArray((JSON.parse(disk) as { runs?: unknown }).runs)) return { exitCode: 0, stdout: ABSENT }
    } catch {
      return { exitCode: 0, stdout: ABSENT }
    }
  }
  files.set(path, `${JSON.stringify(JSON.parse(mine), null, 2)}\n`)

  return { exitCode: 0, stdout: '{"ok": true}\n' }
}

/** A host in memory: every call the hooks make on `$` that leaves the engine is answered here. */
function host(
  on: On,
  files: Map<string, string>,
  how: { launcher?: Launcher; python?: boolean; answer?: string | null; branch?: string } = {},
): { verbs: string[][]; toasts: string[]; gits: string[][]; branch: () => string } {
  const verbs: string[][] = []
  const toasts: string[] = []
  const gits: string[][] = []
  let branch = how.branch ?? 'main'
  on('session.root', () => ({ value: ROOT }))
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
  on('clock.sleep', () => ({ value: undefined }))
  on('clock.now', () => ({ value: 1_800_000_000_000 }))
  on('ui.status', () => ({ value: undefined }))
  // The plugin's own question is the engine's question tool: answered here as the person would, or dismissed (null).
  on('tool.call', (_, e) => {
    if (e.tool !== 'AskUserQuestion') return { deny: `no tool ${String(e.tool)} in this test` }
    if (how.answer === null) return { deny: 'dismissed' }
    const questions = (e as unknown as { questions: Array<{ question: string }> }).questions

    return { result: { questions, answers: { [questions[0]?.question ?? '']: how.answer ?? 'Yes' } } } as never
  })
  on('ui.toast', (_, e) => {
    toasts.push(JSON.stringify(e))

    return { value: undefined }
  })
  on('process.run', (_, e) => {
    const done = (ran: Ran) => ({ value: { ...ran, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } })
    const argv = [...e.argv]
    if (argv[0] === 'git') {
      // git as far as the forks ask it: where the project stands, a switch, and yes to the rest.
      let args = argv.slice(1)
      while (args[0] === '-c') args = args.slice(2)
      gits.push(args)
      if (args[0] === 'config') return done({ exitCode: 0, stdout: 'Tester\n' })
      if (args[0] === 'rev-parse' && args.includes('--abbrev-ref')) return done({ exitCode: 0, stdout: `${branch}\n` })
      if (args[0] === 'rev-parse' && args.includes('--absolute-git-dir')) return done({ exitCode: 0, stdout: '/proj/.git\n' })
      if (args[0] === 'check-ignore') return done({ exitCode: 1, stdout: '' })
      if (args[0] === 'switch') branch = args[args.length - 1] ?? branch

      return done({ exitCode: 0, stdout: '' })
    }
    if (how.python === false) return done({ exitCode: 127, stdout: '' })
    // The probe for Python 3.
    if (argv.includes('-c')) return done({ exitCode: 0, stdout: '3\n' })
    const at = argv.findIndex(one => one.endsWith('launch.py'))
    if (at < 0) return done({ exitCode: 1, stdout: '' })
    const [verb = '', ...rest] = argv.slice(at + 1)
    verbs.push([verb, ...rest])
    const own = how.launcher?.(verb, rest, files)
    if (own) return done(own)
    if (verb === 'folder') return done({ exitCode: 0, stdout: '' })
    if (verb === 'remove') {
      for (const path of rest) files.delete(path)

      return done({ exitCode: 0, stdout: '' })
    }
    if (verb === 'record') return done(recordVerb(rest, files))

    return done({ exitCode: 1, stdout: '' })
  })

  return { verbs, toasts, gits, branch: () => branch }
}

function record(more: Decision[] = []): string {
  return JSON.stringify({
    format: 1,
    runs: [
      {
        id: 'proj/world-1',
        target: 'proj',
        pack: 'ad-hoc',
        world: 1,
        startedAt: '2026-11-27',
        finishedAt: null,
        levels: { '1-1': 'open' },
        decisions: [{ level: '1-1', id: 'name', title: 'Name', answer: 'Demo', isOther: false, at: '2026-11-27T09:00:00.000Z', sources: [] }, ...more],
      },
    ],
    events: [],
  })
}

function held(files: Map<string, string>): Held {
  return JSON.parse(files.get(RECORD) ?? '{}') as Held
}

/** What is left in the run folder of a write's own files: nothing, when the launcher or the plugin removed them. */
function leftOver(files: Map<string, string>): string[] {
  return [...files.keys()].filter(path => path.startsWith(`${RUN}/record-`))
}

const CARD = { tool: 'mcp__siui__card', world: 1, level: '1-1', id: 'stack', title: 'The stack', short: 'Which one', options: [{ label: 'Yes' }, { label: 'No' }] } as const

test('a mark lands in the record through the launcher, under the lock', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  const { verbs } = host(on, files)

  const made = await $.tool.call({ tool: 'mcp__siui__event', kind: 'check', title: 'Try it', world: 1 })

  expect(JSON.parse(String(made.result))).toEqual(expect.objectContaining({ recorded: true, world: 1 }))
  expect(held(files).events.map(one => one.title)).toEqual(['Try it'])
  const write = verbs.find(one => one[0] === 'record')
  expect(write?.slice(1, 3)).toEqual([`${RUN}/record.lock`, RECORD])
  expect(leftOver(files)).toEqual([])
})

for (const tool of ['mcp__siui__event', 'mcp__siui__note'] as const) {
  test(`a record that cannot be read is said in plain words and left as it is: ${tool}`, async ($, on) => {
    const broken = record().slice(0, 80)
    const files = new Map([[RECORD, broken]])
    const { verbs } = host(on, files)

    const made = tool === 'mcp__siui__event'
      ? await $.tool.call({ tool, kind: 'check', title: 'Must be refused', world: 1 })
      : await $.tool.call({ tool, title: 'Must be refused', decision: 'no' })

    expect(files.get(RECORD)).toBe(broken)
    const said = JSON.parse(String(made.result)) as { recorded: boolean; error: string }
    expect(said.recorded).toBe(false)
    expect(said.error).toContain('The decisions file is there but is not a record')
    expect(said.error).toContain('mend the file or move it away')
    // Nothing was handed to the launcher: the read itself refused.
    expect(verbs.filter(one => one[0] === 'record')).toEqual([])
  })
}

test('a file that is JSON and not a record is no record either', async ($, on) => {
  const other = '{"name": "another file altogether"}'
  const files = new Map([[RECORD, other]])
  host(on, files)

  const made = await $.tool.call({ tool: 'mcp__siui__note', title: 'A note', decision: 'yes' })

  expect(files.get(RECORD)).toBe(other)
  expect((JSON.parse(String(made.result)) as { recorded: boolean }).recorded).toBe(false)
})

test('an answer the record cannot take still reaches the assistant, and says so', async ($, on) => {
  const broken = '<<<<<<< HEAD\n{}\n=======\n{}\n>>>>>>> road\n'
  const files = new Map([[RECORD, broken]])
  const { toasts } = host(on, files, { answer: 'Yes' })

  const made = await $.tool.call(CARD)

  expect(files.get(RECORD)).toBe(broken)
  expect(JSON.parse(String(made.result))).toEqual(expect.objectContaining({ id: 'stack', answer: 'Yes', recorded: false }))
  expect(String((made.context ?? []).join(' '))).toContain('The answer was NOT recorded')
  expect(toasts.some(one => one.includes('not recorded'))).toBe(true)
})

test('a card answered lands in its world; answered again it keeps what the board wrote on it', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { answer: 'Yes' })

  const first = await $.tool.call(CARD)
  expect(JSON.parse(String(first.result))).toEqual(expect.objectContaining({ answer: 'Yes' }))
  expect((JSON.parse(String(first.result)) as { recorded?: boolean }).recorded).toBeUndefined()
  expect(held(files).runs[0]?.decisions.map(one => `${one.id}=${one.answer}`)).toEqual(['name=Demo', 'stack=Yes'])

  // The board writes a note on it and queues it; then the card is answered again.
  const now = held(files)
  const stack = now.runs[0]?.decisions.find(one => one.id === 'stack')
  if (stack) Object.assign(stack, { notes: [{ at: 't', text: 'from the board' }], note: 'from the board', queued: true })
  files.set(RECORD, JSON.stringify(now))

  await $.tool.call(CARD)

  const again = held(files).runs[0]?.decisions.filter(one => one.id === 'stack') ?? []
  expect(again.length).toBe(1)
  expect(again[0]?.notes?.[0]?.text).toBe('from the board')
  expect(again[0]?.queued).toBe(true)
})

test('a chat note where a card of its name stands takes an id of its own', async ($, on) => {
  const files = new Map([[RECORD, record([{ level: '1-1', id: 'the-stack', title: 'The stack', answer: 'Python' }])]])
  host(on, files)
  const note = { tool: 'mcp__siui__note', title: 'The stack', decision: 'keep Python for now', level: '1-1' } as const

  const noted = await $.tool.call(note)
  expect((JSON.parse(String(noted.result)) as { id: string }).id).toBe('the-stack-note')
  // Said again, it is the same note, not a third decision.
  await $.tool.call({ ...note, decision: 'keep Python for good' })

  expect(held(files).runs[0]?.decisions.map(one => `${one.id}=${one.answer}`)).toEqual(['name=Demo', 'the-stack=Python', 'the-stack-note=keep Python for good'])
})

test('a card answered where a chat note of its name stands leaves the note beside it', async ($, on) => {
  const files = new Map([[RECORD, record([{ level: '1-1', id: 'stack', title: 'Stack', answer: 'said in the chat', via: 'chat', why: 'because' }])]])
  host(on, files, { answer: 'No' })

  await $.tool.call(CARD)

  expect(held(files).runs[0]?.decisions.map(one => `${one.id}=${one.answer}${one.via ? ` (${one.via})` : ''}`)).toEqual(['name=Demo', 'stack-note=said in the chat (chat)', 'stack=No'])
})

test('a card dismissed beside a chat note of its name is kept as skipped', async ($, on) => {
  const files = new Map([[RECORD, record([{ level: '1-1', id: 'stack', title: 'Stack', answer: 'said in the chat', via: 'chat' }])]])
  // The chat dialog is closed without an answer.
  host(on, files, { answer: null })

  const made = await $.tool.call(CARD)

  expect(JSON.parse(String(made.result))).toEqual(expect.objectContaining({ dismissed: true }))
  expect(held(files).runs[0]?.decisions.map(one => `${one.id}=${one.answer}`)).toEqual(['name=Demo', 'stack-note=said in the chat', 'stack=skipped'])
})

test('a lock held for a moment is waited out; one held too long is said as that, not as a broken file', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  let refusals = 2
  const busy: Launcher = (verb, args) => {
    if (verb !== 'record' || refusals <= 0) return undefined
    refusals -= 1
    files.delete(args[2] ?? '')
    files.delete(args[3] ?? '')

    return { exitCode: 0, stdout: '{"ok": false, "why": "busy", "error": "held"}\n' }
  }
  const { verbs } = host(on, files, { launcher: busy })

  const made = await $.tool.call({ tool: 'mcp__siui__event', kind: 'check', title: 'After a wait', world: 1 })
  expect((JSON.parse(String(made.result)) as { recorded: boolean }).recorded).toBe(true)
  expect(verbs.filter(one => one[0] === 'record').length).toBe(3)
  expect(held(files).events.map(one => one.title)).toEqual(['After a wait'])
  expect(leftOver(files)).toEqual([])

  refusals = 99
  const before = files.get(RECORD)
  const refused = await $.tool.call({ tool: 'mcp__siui__event', kind: 'check', title: 'Never', world: 1 })
  const said = JSON.parse(String(refused.result)) as { recorded: boolean; error: string }
  expect(said.recorded).toBe(false)
  expect(said.error).toContain('held by another program')
  expect(said.error).toContain('the file itself is fine')
  expect(files.get(RECORD)).toBe(before)
})

test('with no Python the record is still written, and still never over a file that cannot be read', async ($, on) => {
  const files = new Map([[RECORD, record()]])
  host(on, files, { python: false })

  const made = await $.tool.call({ tool: 'mcp__siui__event', kind: 'check', title: 'No launcher', world: 1 })
  expect((JSON.parse(String(made.result)) as { recorded: boolean }).recorded).toBe(true)
  expect(held(files).events.map(one => one.title)).toEqual(['No launcher'])
  expect(leftOver(files)).toEqual([])

  const broken = record().slice(0, 60)
  files.set(RECORD, broken)
  const refused = await $.tool.call({ tool: 'mcp__siui__event', kind: 'check', title: 'Never', world: 1 })
  expect((JSON.parse(String(refused.result)) as { recorded: boolean }).recorded).toBe(false)
  expect(files.get(RECORD)).toBe(broken)
})

test('a first answer in a project with no record makes one', async ($, on) => {
  const files = new Map<string, string>()
  host(on, files)

  await $.tool.call({ tool: 'mcp__siui__note', title: 'A first note', decision: 'yes' })

  expect(held(files).runs.flatMap(run => run.decisions.map(one => one.id))).toEqual(['a-first-note'])
})

/** A record whose open world has a fork at 1-1, road a on disk as the record has it. */
function forked(): string {
  const made = JSON.parse(record()) as { runs: Array<Record<string, unknown>> }
  const run = made.runs[0] as Record<string, unknown>
  run.roads = { '1-1': { level: '1-1', at: '2026-11-27T09:00:00.000Z', base: 'main', checkpoint: 'a'.repeat(40), branches: { a: 'fork/1-1-a', b: 'fork/1-1-b' }, onDisk: 'a' } }
  run.levels = { '1-1': 'open', '1-1a': 'open' }

  return JSON.stringify(made)
}
const SAVE_MODE = `${RUN}/save-points.json`
/** A command as the person types it in the composer. */
const TYPED = { origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 80 } } as const

test('a road switch commits nothing when the project stands on neither road', async ($, on) => {
  const files = new Map([[RECORD, forked()], [SAVE_MODE, '{"mode": "tracked"}']])
  const before = files.get(RECORD)
  const { gits, branch } = host(on, files, { branch: 'main' })

  const made = await $.tool.call({ tool: 'mcp__siui__fork', action: 'road', road: 'b' })

  const said = JSON.parse(String(made.result)) as { ok: boolean; text: string }
  expect(said.ok).toBe(false)
  expect(said.text).toContain('the project is on the branch main, not on a road of the fork at 1-1')
  expect(gits.filter(one => ['add', 'commit', 'switch', 'merge'].includes(one[0] ?? ''))).toEqual([])
  expect(branch()).toBe('main')
  expect(files.get(RECORD)).toBe(before)
})

test('a road switch commits on the road the project stands on, and the record held goes over the other whole', async ($, on) => {
  const files = new Map([[RECORD, forked()], [SAVE_MODE, '{"mode": "tracked"}']])
  const { gits, verbs, branch } = host(on, files, { branch: 'fork/1-1-a' })

  const made = await $.tool.call({ tool: 'mcp__siui__fork', action: 'road', road: 'b' })

  expect((JSON.parse(String(made.result)) as { ok: boolean }).ok).toBe(true)
  const commit = gits.find(one => one[0] === 'commit') ?? []
  expect(commit.join(' ')).toContain('Road a of 1-1: before switching')
  expect(branch()).toBe('fork/1-1-b')
  // The record is written whole, since git has just put the other road's file there.
  expect(verbs.find(one => one[0] === 'record')?.[5]).toBe('whole')
  const roads = (JSON.parse(files.get(RECORD) ?? '{}') as { runs: Array<{ roads: Record<string, { onDisk: string }> }> }).runs[0]?.roads
  expect(roads?.['1-1']?.onDisk).toBe('b')
})

test('a world is not reset while the project stands on a road of its fork', async ($, on) => {
  const files = new Map([[RECORD, forked()]])
  const before = files.get(RECORD)
  host(on, files, { branch: 'fork/1-1-a', answer: 'Abandon' })

  const made = await $.tool.call({ tool: 'mcp__siui__fork', action: 'merge' })
  expect(String(made.deny ?? '')).toContain('give the road kept')
  const said = await $.command.run({ command: 'siui', args: 'reset', ...TYPED })

  expect(String(said.text)).toContain('The project is on road a of the fork at 1-1')
  expect(files.get(RECORD)).toBe(before)
})

test('off the roads, a reset closes the world', async ($, on) => {
  const files = new Map([[RECORD, forked()]])
  host(on, files, { branch: 'main', answer: 'Abandon' })

  const said = await $.command.run({ command: 'siui', args: 'reset', ...TYPED })

  expect(String(said.text)).toContain('closed')
  const run = (JSON.parse(files.get(RECORD) ?? '{}') as { runs: Array<{ finishedAt: string | null; abandonedAt?: string }> }).runs[0]
  expect(typeof run?.abandonedAt).toBe('string')
})
