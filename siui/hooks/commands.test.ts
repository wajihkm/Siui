// The prompts a slash command asks for, tried on the hooks themselves: `claude plugin test siui`.
//
// The engine refuses a prompt submitted from a command's own hook (it would wait on the turn that hook holds), and
// the plugin never awaited the call, so `/siui on <pack>` said "the first card is coming" and the chat was never
// told; `/siui back` took an answer back and the card was never shown again; and the board said "working" after a
// `/siui on` that started nothing. What a command asks the chat for now goes out from a timer, after the command
// has answered, and a switch-on with no task starts no turn at all.

import { expect, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { markOf } from './board'

const ROOT = '/proj'
const RECORD = `${ROOT}/.claude/decisions.json`
const RUN = `/home/t/.cache/siui/proj-${markOf(ROOT)}`
const STATUS = `${RUN}/status.json`
const TYPED = { origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 80 } } as const

type Ran = { exitCode: number; stdout: string }
type Seen = { order: string[]; prompts: Array<{ text: string; asUser: unknown }>; timers: number[]; fire: () => Promise<void> }

/** A host in memory. A one-shot timer is kept and fired by the test, so a test says what happened before it and after. */
function host(on: On, files: Map<string, string>): Seen {
  const seen: Seen = { order: [], prompts: [], timers: [], fire: async () => undefined }
  let tell: (() => void) | undefined
  const waiting: Array<() => void> = []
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
  on('clock.after', (_, e) => {
    seen.order.push('timer set')
    seen.timers.push((e as unknown as { ms: number }).ms)

    return new Promise(resolve => {
      waiting.push(() => resolve({ value: undefined } as never))
    }) as never
  })
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', () => ({ value: undefined }))
  on('ui.invalidate', () => ({ value: undefined }))
  const kept = new Map<string, unknown>()
  on('store.set', (_, e) => {
    kept.set(e.key, e.value)

    return { value: undefined }
  })
  on('store.get', (_, e) => ({ value: kept.get(e.key) }) as never)
  on('prompt.submit', (_, e) => {
    seen.order.push('prompt')
    const origin = e.origin as { asUser?: unknown }
    seen.prompts.push({ text: e.text, asUser: origin.asUser })
    tell?.()

    return { text: e.text }
  })
  on('ui.log', () => ({ value: undefined }))
  on('process.run', (_, e) => {
    const done = (ran: Ran) => ({ value: { ...ran, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } })
    const argv = [...e.argv]
    if (argv[0] === 'git') return done({ exitCode: argv.includes('check-ignore') ? 1 : 0, stdout: argv.includes('--abbrev-ref') ? 'main\n' : '' })
    if (argv.includes('-c')) return done({ exitCode: 0, stdout: '3\n' })
    const at = argv.findIndex(one => one.endsWith('launch.py'))
    if (at < 0) return done({ exitCode: 1, stdout: '' })
    const [verb = '', ...rest] = argv.slice(at + 1)
    if (verb === 'record') {
      const [, path = '', baseFile = '', mineFile = ''] = rest
      files.set(path, files.get(mineFile) ?? '')
      files.delete(baseFile)
      files.delete(mineFile)

      return done({ exitCode: 0, stdout: '{"ok": true}\n' })
    }
    if (verb === 'remove') for (const path of rest) files.delete(path)

    return done({ exitCode: 0, stdout: '' })
  })
  // Fires the timers set so far. Their work runs in the plugin's own place and reaches this host in its own time:
  // with a timer fired, the wait ends when its prompt arrives (a prompt that never comes fails the test by its clock).
  seen.fire = () => {
    const due = waiting.splice(0)
    if (due.length === 0) return Promise.resolve()
    const arrived = new Promise<void>(resolve => {
      tell = resolve
    })
    for (const go of due) go()

    return arrived
  }

  return seen
}

function record(decisions: Array<{ level: string; id: string; title: string; answer: string }>): string {
  return JSON.stringify({
    format: 1,
    runs: [{ id: 'proj/world-1', target: 'proj', pack: 'ad-hoc', world: 1, startedAt: '2026-11-27', finishedAt: null, levels: { '1-1': 'open' },
             decisions: decisions.map(one => ({ ...one, isOther: false, at: '2026-11-27T09:00:00.000Z', sources: [] })) }],
    events: [],
  })
}

function status(files: Map<string, string>): { state?: string; detail?: string } {
  return JSON.parse(files.get(STATUS) ?? '{}') as { state?: string; detail?: string }
}

test('switched on with no task, the chat is told with the task and the board does not say it is working', async ($, on) => {
  const files = new Map<string, string>()
  const seen = host(on, files)

  const said = await $.command.run({ command: 'siui', args: 'on', ...TYPED })
  await seen.fire()

  expect(String(said.text)).toContain('Game mode on. Describe the task.')
  // What the model must know rides behind the output, unseen, and starts no turn.
  expect((said.context ?? []).join(' ')).toContain('Turn the task I describe next into levels')
  expect(seen.prompts).toEqual([])
  expect(seen.timers).toEqual([])
  expect(status(files).state).toBe('idle')
})

test('switched on with a pack, the start goes to the chat after the command has answered', async ($, on) => {
  const files = new Map<string, string>([[RECORD, JSON.stringify({ format: 1, runs: [], events: [] })]])
  const seen = host(on, files)

  const said = await $.command.run({ command: 'siui', args: 'on scaffold', ...TYPED })

  expect(String(said.text)).toContain('Game mode on, pack scaffold. The first card is coming.')
  expect(said.context).toBe(undefined)
  // Nothing was submitted from the command's own hook: the engine refuses that, and nobody would hear it.
  expect(seen.prompts).toEqual([])
  expect(seen.order).toEqual(['timer set'])
  expect(status(files).state).toBe('idle')
  await seen.fire()

  expect(seen.order).toEqual(['timer set', 'prompt'])
  expect(seen.prompts.length).toBe(1)
  expect(seen.prompts[0]?.text).toContain('Game mode is on. Read the pack scaffold')
  // The plugin's framed prompt, not the person's words: the chat log takes no line for it.
  expect(seen.prompts[0]?.asUser).toBe(undefined)
  // The pack started a world of the record.
  const runs = (JSON.parse(files.get(RECORD) ?? '{}') as { runs: Array<{ pack: string; world: number }> }).runs
  expect(runs.map(run => [run.pack, run.world])).toEqual([['scaffold', 1]])
})

test('an answer taken back in the chat has its card presented again', async ($, on) => {
  const files = new Map<string, string>([[RECORD, record([{ level: '1-1', id: 'name', title: 'Name', answer: 'Demo' }, { level: '1-1', id: 'license', title: 'License', answer: 'MIT' }])]])
  const seen = host(on, files)

  const said = await $.command.run({ command: 'siui', args: 'back', ...TYPED })

  expect(String(said.text)).toContain('Took back 1-1/license.')
  expect(seen.prompts).toEqual([])
  await seen.fire()

  expect(seen.prompts.map(one => one.text)).toEqual(['Present the card 1-1/license again, with no text before it.'])
  const left = (JSON.parse(files.get(RECORD) ?? '{}') as { runs: Array<{ decisions: Array<{ id: string }> }> }).runs[0]?.decisions.map(one => one.id)
  expect(left).toEqual(['name'])
})

test('with nothing to take back, the chat is asked for nothing', async ($, on) => {
  const files = new Map<string, string>([[RECORD, record([])]])
  const seen = host(on, files)

  const said = await $.command.run({ command: 'siui', args: 'back', ...TYPED })
  await seen.fire()

  expect(String(said.text)).toContain('Nothing to take back')
  expect(seen.prompts).toEqual([])
  expect(seen.timers).toEqual([])
})
