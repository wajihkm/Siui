// The plugin's rules that need no engine, each tried by itself: what a card
// may hold, where a decision goes, what a pack declares, how a path is read
// on each system, which names look like secrets. `claude plugin test siui`.
//
// Two of these rules live a second time in the board's server (the names that
// look like secrets, the pack's headings). The tables here are the ones
// tests/test_board_server.py holds for the server, so the two cannot drift
// apart unseen.

import { expect, test } from 'claude-code/testing'

import type { GameDecision } from '../types'
import type { EngineInterface } from 'claude-code'

import { isBranchName, looksSecret } from './checkpoint'
import { readConfig } from './config'
import { cut, headerOf, isLevel, normaliseCard, statusLine } from './input'
import { kindOf } from './marks'
import { nextCardOf, packCandidates, parsePack } from './pack'
import { baseName, fileUrl, isAbsolute, isNetwork, join, normalise, samePath, trimEnd } from './paths'
import type { GameRecord, GameRun } from './record'
import {
  addDecision,
  dropLast,
  emptyRecord,
  ensureRun,
  hasCastle,
  monthLevel,
  monthTitle,
  noteId,
  openRun,
  overviewOf,
  parseLevel,
  putEvent,
  resumeContext,
  routeDecision,
  summaryLines,
} from './record'

const CARD = { world: 1, level: '1-2', id: 'the-stack', title: 'The stack?', short: 'Which one', options: [{ label: 'Python', effect: 'fast to write' }, { label: 'Rust' }] }

function decision(level: string, id: string, more: Partial<GameDecision> = {}): GameDecision {
  return { level, id, title: id, answer: 'yes', isOther: false, at: '2026-11-29T09:00:00.000Z', sources: [], ...more }
}

function run(world: number, more: Partial<GameRun> = {}): GameRun {
  return { id: `demo/world-${world}`, target: 'demo', pack: 'ad-hoc', world, startedAt: '2026-11-29', finishedAt: null, levels: {}, decisions: [], ...more }
}

// ------------------------------------------------------------------------------------------------ the card

test('a card is refused in plain words when a required part is missing', () => {
  expect(normaliseCard({ ...CARD, level: 'two' })).toBe('level must look like "1-2"')
  expect(String(normaliseCard({ ...CARD, id: '!' }))).toContain('id must be a slug')
  expect(normaliseCard({ ...CARD, title: '  ' })).toBe('title is required')
  expect(normaliseCard({ ...CARD, short: undefined })).toBe('short is required')
  expect(String(normaliseCard({ ...CARD, options: [{ effect: 'no label' }, 7, null] }))).toContain('options must hold 1-4 entries')
})

test('a card is made whole: caps kept, the world read off the level, a question made of the title', () => {
  const made = normaliseCard({ ...CARD, world: undefined, level: ' 3-1 ', id: 'The Stack!', title: 'x'.repeat(200), recommended: 'Rust', kind: 'nonsense' })
  if (typeof made === 'string') throw new Error(made)
  expect(made.world).toBe(3)
  expect(made.level).toBe('3-1')
  expect(made.id).toBe('the-stack')
  expect(made.title.length).toBeLessThanOrEqual(60)
  expect(made.kind).toBe('decision')
  expect(made.recommended).toBe('Rust')
  expect(made.question.endsWith('?')).toBe(true)
  const asked = normaliseCard(CARD)
  if (typeof asked === 'string') throw new Error(asked)
  expect(asked.question).toBe('The stack?')
})

test('options: no label twice, four at most, a recommendation only when it is one of them, Stop beside a lone option', () => {
  const many = normaliseCard({ ...CARD, recommended: 'Go', options: [{ label: 'A' }, { label: 'A' }, { label: 'B' }, { label: 'C' }, { label: 'D' }, { label: 'E' }] })
  if (typeof many === 'string') throw new Error(many)
  expect(many.options.map(one => one.label)).toEqual(['A', 'B', 'C', 'D'])
  expect(many.recommended).toBeUndefined()
  const alone = normaliseCard({ ...CARD, kind: 'info', options: [{ label: 'OK' }] })
  if (typeof alone === 'string') throw new Error(alone)
  expect(alone.options.map(one => one.label)).toEqual(['OK', 'Stop'])
})

test('sources: the ones read come first, no path twice, the rest beyond six go to the extras', () => {
  const sources = [
    ...Array.from({ length: 7 }, (_, n) => ({ path: `guess-${n}.md`, use: 'maybe' })),
    { path: 'read.md', use: 'used', role: 'both' },
    { path: 'read.md', use: 'used' },
    { path: '  ' },
  ]
  const made = normaliseCard({ ...CARD, sources })
  if (typeof made === 'string') throw new Error(made)
  expect(made.sources.length).toBe(6)
  // Its name, when none is given, is the file's, without the ending of a document; a source file keeps its own.
  expect(made.sources[0]).toEqual(expect.objectContaining({ path: 'read.md', use: 'used', role: 'both', name: 'read' }))
  const code = normaliseCard({ ...CARD, sources: [{ path: 'src/app.py' }] })
  if (typeof code === 'string') throw new Error(code)
  expect(code.sources[0]).toEqual(expect.objectContaining({ name: 'app.py', role: 'in', use: 'maybe' }))
  expect((made.extraSources ?? []).length).toBe(2)
  expect([...made.sources, ...(made.extraSources ?? [])].filter(one => one.path === 'read.md').length).toBe(1)
})

test('the small helpers of a card', () => {
  expect(isLevel('1-2')).toBe(true)
  expect(isLevel('3-3b')).toBe(true)
  expect(isLevel('1-2c')).toBe(false)
  expect(isLevel(12)).toBe(false)
  expect(cut('  a   b\n c  ', 5).length).toBeLessThanOrEqual(5)
  expect(cut(7, 5)).toBe('')
  const made = normaliseCard({ ...CARD, levelTitle: 'Stack', index: 2, count: 3 })
  if (typeof made === 'string') throw new Error(made)
  expect(statusLine(made)).toBe('Game · 1-2 Stack · 2/3')
  expect(headerOf(made)).toBe('1-2 #2')
  expect(headerOf({ ...made, kind: 'boss' })).toBe('1-2 boss')
})

// ------------------------------------------------------------------------------------------------ the record

test('a level id is read into its numbers and its road', () => {
  expect(parseLevel('3-3b')).toEqual([3, 3, 'b'])
  expect(parseLevel('12-4')).toEqual([12, 4, ''])
  expect(parseLevel('nope')).toEqual([0, 0, ''])
  expect(monthLevel('2026-11-29T09:00:00.000Z')).toBe('0-202611')
  expect(monthTitle('2026-11-29T09:00:00.000Z')).toBe('November 2026')
})

test('a decision goes to the open world it names, to a closed world whose stage it names, else to the side quests', () => {
  const record: GameRecord = { format: 1, runs: [run(1, { finishedAt: '2026-11-01', levels: { '1-1': 'done' } }), run(2, { levels: { '2-1': 'open' } })], events: [] }
  const now = '2026-11-29T09:00:00.000Z'
  // The open world, whatever stage is named.
  expect(routeDecision(record, 'demo', 2, '2-9', now)).toEqual({ run: record.runs[1], level: '2-9' })
  // A closed world: only for one of its own stages.
  expect(routeDecision(record, 'demo', 1, '1-1', now).run).toBe(record.runs[0])
  const aside = routeDecision(record, 'demo', 1, '1-7', now)
  expect(aside.run.world).toBe(0)
  expect(aside.level).toBe('0-202611')
  expect(aside.levelTitle).toBe('November 2026')
  // A world never seen, and world 0 itself: the side quests, made once.
  expect(routeDecision(record, 'demo', 9, '9-1', now).run).toBe(aside.run)
  expect(routeDecision(record, 'demo', 0, '0-1', now).run).toBe(aside.run)
  expect(record.runs.filter(one => one.world === 0).length).toBe(1)
  // The side quests never count as the open world.
  expect(openRun(record)).toBe(record.runs[1])
})

test('a world run a second time gets an id of its own', () => {
  const record = emptyRecord()
  const first = ensureRun(record, 'demo', 'scaffold', 1, '2026-11-01T00:00:00.000Z')
  expect(ensureRun(record, 'demo', 'scaffold', 1, '2026-11-02T00:00:00.000Z')).toBe(first)
  first.finishedAt = '2026-11-03'
  const second = ensureRun(record, 'demo', 'scaffold', 1, '2026-11-04T00:00:00.000Z')
  expect([first.id, second.id]).toEqual(['demo/world-1', 'demo/world-1-2'])
})

test('an answer opens its level, replaces the same card, and keeps what the board wrote on the old entry', () => {
  const open = run(1)
  addDecision(open, decision('1-1', 'name', { answer: 'Demo' }), 'Identity', 3)
  expect(open.levels).toEqual({ '1-1': 'open' })
  expect(open.levelTitles).toEqual({ '1-1': 'Identity' })
  expect(open.levelCounts).toEqual({ '1-1': 3 })
  const held = open.decisions[0] as GameDecision
  Object.assign(held, { notes: [{ at: 't', text: 'from the board' }], queued: true, built: true })
  addDecision(open, decision('1-1', 'name', { answer: 'Beacon' }))
  expect(open.decisions.length).toBe(1)
  expect(open.decisions[0]).toEqual(expect.objectContaining({ answer: 'Beacon', queued: true, built: true }))
  // In a world already applied, a late decision joins without reopening its level.
  const closed = run(2, { finishedAt: '2026-11-01', levels: { '2-1': 'done' } })
  addDecision(closed, decision('2-1', 'late'))
  addDecision(closed, decision('2-4', 'later'))
  expect(closed.levels).toEqual({ '2-1': 'done', '2-4': 'done' })
})

test('a chat note and a card of one name stand side by side', () => {
  const open = run(1, { decisions: [decision('1-1', 'stack', { answer: 'Python' })] })
  expect(noteId(open, '1-1', 'stack')).toBe('stack-note')
  expect(noteId(open, '1-1', 'other')).toBe('other')
  expect(noteId(open, '1-2', 'stack')).toBe('stack')
  addDecision(open, decision('1-1', 'stack', { answer: 'said in the chat', via: 'chat' }))
  expect(open.decisions.map(one => `${one.id}=${one.answer}`)).toEqual(['stack=Python', 'stack-note=said in the chat'])
  // The other way round: the note stood first.
  const noted = run(2, { decisions: [decision('2-1', 'stack', { answer: 'noted', via: 'chat' })] })
  addDecision(noted, decision('2-1', 'stack', { answer: 'Rust' }))
  expect(noted.decisions.map(one => `${one.id}=${one.answer}`)).toEqual(['stack-note=noted', 'stack=Rust'])
})

test('taking back takes the last card answer, never a chat note or a skipped card', () => {
  const open = run(1, {
    levels: { '1-1': 'open', '1-2': 'open' },
    decisions: [decision('1-1', 'name'), decision('1-2', 'stack'), decision('1-2', 'aside', { via: 'chat' }), decision('1-2', 'later', { via: 'skipped' })],
  })
  expect(dropLast(open)?.id).toBe('stack')
  // Its level still holds a note and a skipped card: the level's flag stays.
  expect(open.levels['1-2']).toBe('open')
  expect(dropLast(open)?.id).toBe('name')
  expect(open.levels['1-1']).toBeUndefined()
  expect(dropLast(open)).toBeUndefined()
  expect(open.decisions.map(one => one.id)).toEqual(['aside', 'later'])
})

test('the overview: done by count, the current level, the boss by its place or its name', () => {
  const open = run(1, {
    plan: [{ level: '1-1', title: 'Identity', count: 2 }, { level: '1-2', title: 'Stack', count: 2 }, { level: '1-3', title: 'Review' }],
    levels: { '1-1': 'open', '1-2': 'open' },
    decisions: [decision('1-1', 'name'), decision('1-1', 'purpose'), decision('1-2', 'stack'), decision('1-2', 'aside', { via: 'chat' }), decision('1-2', 'later', { via: 'skipped' })],
  })
  const views = overviewOf(open)
  expect(views.map(one => `${one.level}:${one.state}:${one.decided}`)).toEqual(['1-1:done:2', '1-2:current:1', '1-3:ahead:0'])
  expect(views[1]?.chat.length).toBe(1)
  expect(views[1]?.skipped.length).toBe(1)
  expect(views.map(one => one.isBoss)).toEqual([false, false, true])
  // With no plan, a level named for the boss is one.
  const adhoc = run(2, { levels: { '2-1': 'open', '2-2': 'open' }, levelTitles: { '2-2': 'The Boss' }, decisions: [decision('2-1', 'a')] })
  expect(overviewOf(adhoc).map(one => one.isBoss)).toEqual([false, true])
  // A plan that ends in a boss level is a review due, not a review answered.
  expect(hasCastle(open)).toBe(false)
  open.boss = { level: '1-3', answer: 'Apply', at: '2026-11-29T10:00:00.000Z' }
  expect(hasCastle(open)).toBe(true)
})

test('the summary and the resume lines name ids and answers, one line per level', () => {
  const open = run(1, { levels: { '1-1': 'open' }, levelTitles: { '1-1': 'Identity' }, decisions: [decision('1-1', 'name', { answer: 'Demo' }), decision('1-1', 'aside', { answer: 'later', via: 'chat' })] })
  expect(summaryLines(open, '2026-11-29')).toEqual(['- 2026-11-29 [decision] World 1 level 1-1 (identity): name=Demo; aside=later (chat). Record: .claude/decisions.json'])
  expect(resumeContext({ format: 1, runs: [], events: [] })).toBe('No open run.')
  const context = resumeContext({ format: 1, runs: [open], events: [] })
  expect(context).toContain('Open run: world 1, pack ad-hoc, target demo.')
  expect(context).toContain('1-1/name (name): Demo')
})

test('a mark is added once and updated by its id', () => {
  const record = emptyRecord()
  const mark = { id: 'enemy-leak-090000', kind: 'enemy' as const, title: 'A leak', world: 1, level: '1-1', at: 't', status: 'open' as const }
  putEvent(record, mark)
  putEvent(record, { ...mark, status: 'done', doneAt: 't2' })
  expect(record.events?.length).toBe(1)
  expect(record.events?.[0]).toEqual(expect.objectContaining({ status: 'done', doneAt: 't2', title: 'A leak' }))
  expect(kindOf('Bug')).toBe('enemy')
  expect(kindOf(' feature ')).toBe('powerup')
  expect(kindOf('nothing of the kind')).toBeUndefined()
  expect(kindOf(4)).toBeUndefined()
})

// ------------------------------------------------------------------------------------------------ packs

const PACK = [
  '# World 2: the property app',
  '',
  '## Level 2-1 · Listing (2 cards)',
  '',
  '| id | card | options |',
  '|---|---|---|',
  '| `fields` | Which fields | a, b |',
  '| `photos` | How many photos | 1, 5 |',
  '| `fields` | Said twice | x |',
  '',
  '## Notes',
  '| `not-a-card` | Outside any level | - |',
  '',
  '## Level 2-2: Search',
  '| `filters` | Filters | none, some |',
  '## Level 2-1 - Said twice',
  '| `ghost` | In a level named twice | - |',
  '## Level 2-3 - Boss (1 card)',
].join('\n')

test('a pack declares its levels and their cards, each once', () => {
  expect(parsePack(PACK)).toEqual([
    { level: '2-1', title: 'Listing', count: 2, cards: [{ id: 'fields', title: 'Which fields' }, { id: 'photos', title: 'How many photos' }] },
    { level: '2-2', title: 'Search', cards: [{ id: 'filters', title: 'Filters' }] },
    { level: '2-3', title: 'Boss', count: 1 },
  ])
  expect(parsePack('just words\n# and a title')).toEqual([])
})

test('the next card of a plan: the first not answered, on the road that is on disk', () => {
  const plan = parsePack(PACK)
  const answered = (level: string, id: string, via?: string) => ({ level, id, ...(via ? { via } : {}) })
  expect(nextCardOf({ plan, levels: {}, decisions: [] })).toEqual({ level: '2-1', id: 'fields', title: 'Which fields' })
  // A chat note or a skipped card of the same name is no answer to it.
  expect(nextCardOf({ plan, levels: {}, decisions: [answered('2-1', 'fields', 'chat'), answered('2-1', 'photos', 'skipped')] })?.id).toBe('fields')
  expect(nextCardOf({ plan, levels: {}, decisions: [answered('2-1', 'fields')] })?.id).toBe('photos')
  expect(nextCardOf({ plan, levels: { '2-1': 'done' }, decisions: [] })?.id).toBe('filters')
  // A forked stage: what was answered before the fork is shared, the rest is asked on the road on disk.
  const roads = { '2-1': { onDisk: 'b' as const } }
  expect(nextCardOf({ plan, levels: {}, roads, decisions: [answered('2-1', 'fields')] })).toEqual({ level: '2-1b', id: 'photos', title: 'How many photos' })
  expect(nextCardOf({ plan, levels: { '2-1b': 'done' }, roads, decisions: [] })?.id).toBe('filters')
  expect(nextCardOf({ plan, levels: { '2-1': 'done', '2-2': 'done' }, decisions: [] })).toBeUndefined()
})

test('where a pack may be: the project first, a name that is a path nowhere', () => {
  expect(packCandidates('release.md', '/proj/', '/home/t', '/plugin', ['docs/packs', '/abs/packs/'])).toEqual([
    '/proj/.claude/skills/decision-cards/packs/release.md',
    '/proj/docs/packs/release.md',
    '/abs/packs/release.md',
    '/plugin/packs/release.md',
    '/home/t/.claude/skills/decision-cards/packs/release.md',
  ])
  for (const name of ['../outside', 'a/b', 'a\\b', '', '..']) expect(packCandidates(name, '/proj', '/home/t', '/plugin')).toEqual([])
})

// ------------------------------------------------------------------------------------------------ paths

test('a path is read the same on every system', () => {
  for (const path of ['/home/x', '\\share', 'C:\\Users\\x', 'c:/users/x', 'C:x', '\\\\server\\share']) expect(isAbsolute(path)).toBe(true)
  for (const path of ['a/b', './a', '.claude/decisions.json', '']) expect(isAbsolute(path)).toBe(false)
  for (const path of ['\\\\server\\share\\x', '//server/share', '  //server/share']) expect(isNetwork(path)).toBe(true)
  for (const path of ['/home/x', 'C:\\x', 'a//b']) expect(isNetwork(path)).toBe(false)
  expect(trimEnd('/a/b//')).toBe('/a/b')
  expect(baseName('C:\\Users\\x\\proj\\')).toBe('proj')
  expect(baseName('/home/x/proj')).toBe('proj')
  expect(join('/a/', './b', 'c')).toBe('/a/b/c')
  expect(normalise('C:\\Users\\X\\')).toBe('c:/Users/X')
  expect(samePath('C:\\Users\\X', 'c:/users/x/')).toBe(true)
  expect(samePath('/home/X', '/home/x')).toBe(false)
  expect(fileUrl('/home/x y/a.md')).toBe('file:///home/x%20y/a.md')
  expect(fileUrl('C:\\Users\\x\\a.md')).toBe('file:///C:/Users/x/a.md')
})

// ------------------------------------------------------------------------------------------------ what a save point leaves out

// The same two lists as tests/test_board_server.py (test_which_names_look_like_secrets): the server holds this rule too.
const SECRET = [
  '.env', 'a/.env', '.env.local', '.env-production', '.envrc', 'prod.env', 'x.pem', 'deploy/server.key', 'id_rsa', '.ssh/id_ed25519',
  'id_rsa_github', 'terraform.tfvars', 'terraform.tfstate', 'terraform.tfstate.backup', 'service-account.json', 'serviceaccount-prod.json',
  'client_secret_123.json', 'kubeconfig', 'dev.kubeconfig', '.htpasswd', '.pgpass', '.npmrc', 'credentials.json', 'credentials',
  'secrets.yaml', 'config/secrets.toml', 'secret', '.docker/config.json', 'a.p12', 'x.kdbx', 'cert.pfx', 'store.jks',
  'release.keystore', 'putty.ppk', '.netrc', '.pypirc', '.git-credentials', '.dockercfg', 'id_dsa', '.ssh/id_ecdsa', '.secrets',
  '.credentials.json', 'gcp-service-account.json', 'terraform.tfvars.json',
]
const SHARED = [
  '.env.example', '.env.sample', 'a/.env.template', 'example.env', 'config/sample.env', 'id_rsa.pub', '.ssh/id_ed25519.pub', 'src/app.py',
  'README.md', 'environment.ts', 'keyboard.py', 'docs/secrets-management.md', 'src/env.py', 'package.json', 'tokens.css', 'secretary.txt',
  'credentials-form.tsx', 'credentials.ts', 'secrets.py', 'src/secrets.rs', '.envoy.yaml', 'service_account_test.go',
  'client-secret-rotation.md', 'templates/serviceaccount.yaml', 'chart/templates/service-account.yaml',
]

test('which names look like secrets: the plugin and the board\'s server agree', () => {
  expect(SECRET.filter(one => !looksSecret(one))).toEqual([])
  expect(SHARED.filter(one => looksSecret(one))).toEqual([])
})

test('a branch name read from the record is a plain name, never an option', () => {
  for (const name of ['main', 'feature/x', 'fork/2-2-a', 'v1.2.1', 'a_b']) expect(isBranchName(name)).toBe(true)
  for (const name of ['--upload-pack=touch /tmp/x', '-b', 'a..b', 'with space', '', 'x'.repeat(201), 7, null, 'ref:evil']) expect(isBranchName(name)).toBe(false)
})

// ------------------------------------------------------------------------------------------------ the project's configuration

/** An engine that holds a few files and a debug log, for the one function here that reads a file. */
function reading(files: Record<string, string>, logs: string[] = []): EngineInterface {
  return {
    fs: { exists: async (path: string) => path in files, read: async (path: string) => files[path] ?? '' },
    plugin: { root: '/plugin' },
    ui: { log: (text: string) => void logs.push(text) },
  } as unknown as EngineInterface
}

test('the project\'s configuration is a file of the repository: only what is safe is taken from it', async () => {
  const asked = { record: '/etc/passwd', chatLog: 'src', boardPort: 80, packs: ['docs/packs', '/abs', '../up', '//host/share', '', 5], caps: { title: 10, options: 9, short: 0 }, theme: { universe: 'Not A Name!' } }
  const made = await readConfig(reading({ '/proj/.claude/siui.json': JSON.stringify(asked) }), '/proj')
  // A record or a log outside the project, a log that is not one file of its kind, a port below the open ones: the defaults.
  expect(made.record).toBe('.claude/decisions.json')
  expect(made.chatLog).toBe('.claude/chat-log.jsonl')
  expect(made.boardPort).toBe(5131)
  expect(made.universe).toBe('classic')
  // Packs: folders of the project only.
  expect(made.packs).toEqual(['docs/packs'])
  // Caps may be lowered, never raised, never to nothing.
  expect(made.caps.title).toBe(10)
  expect(made.caps.options).toBe(4)
  expect(made.caps.short).toBe(120)

  const taken = await readConfig(reading({ '/proj/.claude/siui.json': JSON.stringify({ record: 'docs/decisions.json', chatLog: 'logs/chat.jsonl', boardPort: 6000 }) }), '/proj/')
  expect([taken.record, taken.chatLog, taken.boardPort]).toEqual(['docs/decisions.json', 'logs/chat.jsonl', 6000])
  for (const path of ['../decisions.json', 'a/../../b.json', 'C:\\x.json']) {
    expect((await readConfig(reading({ '/proj/.claude/siui.json': JSON.stringify({ record: path }) }), '/proj')).record).toBe('.claude/decisions.json')
  }
})

test('a configuration that is not JSON leaves the defaults and a line in the debug log', async () => {
  const logs: string[] = []
  const made = await readConfig(reading({ '/proj/.claude/siui.json': '{ "record": ' }, logs), '/proj')
  expect(made.record).toBe('.claude/decisions.json')
  expect(logs.length).toBe(1)
  expect(logs[0]).toContain('siui: reading .claude/siui.json (the defaults are used) failed')
  // No file at all is no failure.
  const quiet: string[] = []
  await readConfig(reading({}, quiet), '/proj')
  expect(quiet).toEqual([])
})
