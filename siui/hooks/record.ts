// The record of decisions: one JSON file in the project that runs the mode,
// `.claude/decisions.json`, holding every run (one per world) with its levels
// and the answers. Read-modify-write on every answer; a re-answer of the same
// level/id replaces the entry. The board's server writes the same file (queue
// marks, notes, events, a card taken back), so a write here hands over only
// what this side changed: the launcher lays it over the file as it is at that
// moment, under the lock the two writers share, and the file lands through a
// rename, never half-written. A file that is there and cannot be read is
// never taken for an empty record: the read fails and says so.

import type { EngineInterface } from 'claude-code'

import type { GameDecision, GameEvent } from '../types'
import { boardPaths } from './board'
import type { RunFork } from './checkpoint'
import type { PlanLevel } from './pack'
import { nextCardOf } from './pack'
import { baseName, join, launch, trace } from './paths'
import { words } from './words'

export const RECORD_PATH = '.claude/decisions.json'

/** The time part of an ISO stamp as an id suffix: "2026-10-26T14:05:09.123Z" → "140509". */
export function timeSuffix(iso: string): string {
  return iso.slice(11, 19).replace(/:/g, '')
}

export type GameRun = {
  id: string
  target: string
  pack: string
  world: number
  startedAt: string
  finishedAt: string | null
  /** Set when the run was closed by a reset, not by a boss: the world shows as abandoned. */
  abandonedAt?: string
  levels: Record<string, 'open' | 'done'>
  /** Level titles and card counts, as the cards named them. */
  levelTitles?: Record<string, string>
  levelCounts?: Record<string, number>
  /** The pack's levels in order, read when the run started. */
  plan?: PlanLevel[]
  decisions: GameDecision[]
  /** The stages forked, by level: two roads each, a and b, one on disk until the castle merges. */
  roads?: Record<string, RunFork>
  /**
   * The answer that applied the world on its review card, the boss (the
   * card's first option, or the one it recommended): `done` closes the world
   * only after one, so a world half answered is not closed by a call made too
   * soon. Any other answer to the boss, or a card answered after it, takes it
   * away: the review comes again.
   */
  boss?: { level: string; answer: string; at: string }
}

/** The fork still open on a run, if any: not merged yet. */
export function openFork(run: GameRun): RunFork | undefined {
  return Object.values(run.roads ?? {}).find(one => one.merged === undefined)
}

/** A level id split into its numbers and its road letter: "3-3b" → [3, 3, "b"]. */
export function parseLevel(level: string): [number, number, string] {
  const m = /^(\d+)-(\d+)([ab])?$/.exec(level)

  return m ? [Number(m[1]), Number(m[2]), m[3] ?? ''] : [0, 0, '']
}

export type GameRecord = { format: 1; runs: GameRun[]; events?: GameEvent[] }

/** One level as the map and the status show it. */
export type LevelView = {
  level: string
  title: string
  count: number | undefined
  /** Cards answered; chat decisions count toward no level. */
  decided: number
  state: 'done' | 'current' | 'open' | 'ahead'
  isBoss: boolean
  /** The answered cards. */
  decisions: GameDecision[]
  /** The decisions taken in the chat and recorded with the `note` tool. */
  chat: GameDecision[]
  /** The cards dismissed: kept as skipped, counted nowhere, presented again later. */
  skipped: GameDecision[]
}

export function isSkipped(one: GameDecision): boolean {
  return one.via === 'skipped'
}

export function isChatDecision(one: GameDecision): boolean {
  return one.via === 'chat'
}

export function emptyRecord(): GameRecord {
  return { format: 1, runs: [], events: [] }
}

/** Adds an event, or updates the one with its id (title, text, status, where it leads). */
export function putEvent(record: GameRecord, event: GameEvent): GameEvent {
  const events = record.events ?? []
  const at = events.findIndex(one => one.id === event.id)
  if (at >= 0) events[at] = { ...events[at], ...event }
  else events.push(event)
  record.events = events

  return events[at >= 0 ? at : events.length - 1] as GameEvent
}

export function recordPath(root: string, relative: string = RECORD_PATH): string {
  return join(root, relative.replace(/^\.?\//, ''))
}

export function targetOf(root: string): string {
  return baseName(root) || 'project'
}

function asText(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback
}

/** A run as the file holds it, made whole: every list present, the world a number, the strings strings. */
function normaliseRun(raw: unknown): GameRun | undefined {
  if (!raw || typeof raw !== 'object') return undefined
  const given = raw as Record<string, unknown>
  const world = typeof given.world === 'number' ? given.world : Number(given.world)
  const levels: GameRun['levels'] = {}
  if (given.levels && typeof given.levels === 'object') {
    for (const [level, state] of Object.entries(given.levels as Record<string, unknown>)) {
      if (state === 'done' || state === 'open') levels[level] = state
    }
  }
  const decisions = (Array.isArray(given.decisions) ? given.decisions : []).filter(
    (one): one is GameDecision => !!one && typeof one === 'object' && typeof (one as GameDecision).id === 'string' && typeof (one as GameDecision).level === 'string',
  )
  const run: GameRun = {
    ...(given as Partial<GameRun>),
    id: asText(given.id, `run-${Number.isFinite(world) ? world : 0}`),
    target: asText(given.target, 'project'),
    pack: asText(given.pack, 'ad-hoc'),
    world: Number.isFinite(world) ? world : 0,
    startedAt: asText(given.startedAt),
    finishedAt: typeof given.finishedAt === 'string' ? given.finishedAt : null,
    levels,
    decisions,
  }
  if (typeof given.abandonedAt !== 'string') delete run.abandonedAt

  return run
}

/** An event as the file holds it, made whole; one without an id, a kind or a level is dropped. */
function normaliseEvent(raw: unknown): GameEvent | undefined {
  if (!raw || typeof raw !== 'object') return undefined
  const given = raw as Record<string, unknown>
  if (typeof given.id !== 'string' || typeof given.kind !== 'string') return undefined
  const world = typeof given.world === 'number' ? given.world : Number(given.world)

  return {
    ...(given as unknown as GameEvent),
    id: given.id,
    title: asText(given.title, given.id),
    world: Number.isFinite(world) ? world : 0,
    level: asText(given.level, '0-0'),
    at: asText(given.at),
    status: given.status === 'done' ? 'done' : 'open',
  }
}

/** The record a JSON text holds, every run and event normalised; undefined when the text is not a record. */
function parseRecord(text: string): GameRecord | undefined {
  try {
    const parsed = JSON.parse(text) as Partial<GameRecord>
    if (!parsed || !Array.isArray(parsed.runs)) return undefined
    const runs: GameRun[] = []
    for (const raw of parsed.runs) {
      const run = normaliseRun(raw)
      if (run) runs.push(run)
    }
    const events: GameEvent[] = []
    for (const raw of Array.isArray(parsed.events) ? parsed.events : []) {
      const event = normaliseEvent(raw)
      if (event) events.push(event)
    }

    return { format: 1, runs, events }
  } catch {
    return undefined
  }
}

const TROUBLE = 'The decisions file'

/** Why the record could not be read or written, each with what to do about it: only a file that is itself at fault is to be mended. */
const TROUBLES = {
  unreadable: 'is there but is not a record that can be read (not valid JSON, or not in its shape). Nothing was changed: mend the file or move it away, then try again.',
  unread: 'is there but cannot be read (it may be too large, or not yours to read). Nothing was changed: see to the file, then try again.',
  busy: 'is held by another program for too long. Nothing was changed, and the file itself is fine: try again in a moment.',
  write: 'could not be written (its folder may be full, or not yours to write). Nothing was changed, and the file itself is fine: try again.',
} as const
type Trouble = keyof typeof TROUBLES

/**
 * The record's file could not be read or written. The message is one plain
 * line in fixed words (never a path or a text of the project's, which the
 * assistant would read as the person's); nothing was changed.
 */
export class RecordError extends Error {
  readonly why: Trouble

  constructor(why: Trouble) {
    super(`${TROUBLE} ${TROUBLES[why]}`)
    this.name = 'RecordError'
    this.why = why
  }
}

/**
 * The line of a record error, from whatever a hook's catch was handed (the
 * error itself, or the engine's account of it, which may put a name before
 * the message); '' when the failure was something else.
 */
export function recordTrouble(error: unknown): string {
  const message = error && typeof error === 'object' && typeof (error as { message?: unknown }).message === 'string' ? (error as { message: string }).message : ''
  const at = message.indexOf(TROUBLE)

  return at >= 0 ? message.slice(at) : ''
}

/** Each record as it was read, as text: a write hands it over beside the record as it is held, so only what changed between the two is written. */
const bases = new WeakMap<GameRecord, string>()
/** The record files read this session with something in them: one found missing later is looked for again before it is taken for gone. */
const readWithContent = new Set<string>()

function remember(record: GameRecord): GameRecord {
  bases.set(record, JSON.stringify(record))

  return record
}

async function pause($: EngineInterface): Promise<void> {
  try {
    await $.clock.sleep(120)
  } catch {
    // an engine without a clock: the next try comes at once
  }
}

/**
 * Reads the record. No file, or an empty one, is an empty record. A file that
 * is there and is not a record (not JSON, not its shape, not readable, too
 * large for the engine to read) is tried again twice, a moment apart, since
 * git or an editor may be in the middle of writing it; then the read fails
 * with a RecordError. It is never taken for an empty record, which the next
 * write would put in its place.
 */
export async function readRecord($: EngineInterface, root: string, relative: string = RECORD_PATH): Promise<GameRecord> {
  const path = recordPath(root, relative)
  let why: Trouble = 'unread'
  for (let attempt = 0; attempt < 3; attempt += 1) {
    if (attempt > 0) await pause($)
    let text = ''
    if (await $.fs.exists(path)) {
      try {
        text = await $.fs.read(path)
      } catch {
        why = 'unread'
        continue
      }
    }
    if (text.trim() === '') {
      // A record read a moment ago and gone or empty now is most often git writing the tree again: looked for once more.
      if (readWithContent.has(path) && attempt < 2) continue

      return remember(emptyRecord())
    }
    const parsed = parseRecord(text)
    if (parsed) {
      readWithContent.add(path)

      return remember(parsed)
    }
    why = 'unreadable'
  }
  throw new RecordError(why)
}

/**
 * The fields the board writes on a decision, and the mark that its work was
 * done: they stay with a decision whatever is made of it here (the launcher
 * keeps them too, `BOARD_FIELDS` in board/recordfile.py).
 */
const BOARD_FIELDS = ['queued', 'started', 'built', 'notes', 'note'] as const

/**
 * The stand-in for the launcher's merge, used only where the launcher gives
 * no answer (see `writeRecord`): lays the record in memory over the one on
 * disk, in place. A run in both keeps memory's decisions, each taking
 * what the file's copy holds of the board's fields when memory lacks them. A
 * run or an event only the file has is added; an event in both is memory's.
 */
function mergeInto(memory: GameRecord, disk: GameRecord): void {
  for (const theirs of disk.runs) {
    const mine = memory.runs.find(one => one.id === theirs.id)
    if (!mine) {
      memory.runs.push(theirs)
      continue
    }
    for (const had of theirs.decisions) {
      const kept = mine.decisions.find(one => one.level === had.level && one.id === had.id)
      if (!kept) continue
      for (const field of BOARD_FIELDS) {
        if (kept[field] === undefined && had[field] !== undefined) (kept as Record<string, unknown>)[field] = had[field]
      }
    }
  }
  const events = memory.events ?? []
  for (const theirs of disk.events ?? []) {
    if (!events.some(one => one.id === theirs.id)) events.push(theirs)
  }
  memory.events = events
}

/** The run folders made sure of this session, and a count that keeps two writes of one millisecond apart. */
const foldersMade = new Set<string>()
let writes = 0

/**
 * Hands a change to the launcher: the record as it was read and as it is
 * held, in two files of the run folder, which the launcher removes. Resolves
 * what the launcher said, or undefined when it gave no answer at all (no
 * Python here, a run folder that cannot be used, a launcher that died).
 */
async function handOver($: EngineInterface, root: string, path: string, base: string, mine: string, whole: boolean): Promise<{ ok?: unknown; why?: unknown } | undefined> {
  try {
    const { run } = await boardPaths($, root)
    if (!foldersMade.has(run) && (await launch($, ['folder', run])).exitCode === 0) foldersMade.add(run)
    if (!foldersMade.has(run)) return undefined
    writes += 1
    const name = `${run}/record-${Date.now()}-${writes}`
    await $.fs.write(`${name}-base.json`, base)
    await $.fs.write(`${name}-mine.json`, mine)
    // The lock waits five seconds at most, a vanished file a little longer: the launcher answers well inside this.
    const ran = await launch($, ['record', `${run}/record.lock`, path, `${name}-base.json`, `${name}-mine.json`, ...(whole ? ['whole'] : [])], 20_000)
    const last = ran.stdout.trim().split('\n').pop() ?? ''
    let said: { ok?: unknown; why?: unknown } | undefined
    try {
      said = last === '' ? undefined : (JSON.parse(last) as { ok?: unknown; why?: unknown })
    } catch {
      said = undefined
    }
    // The launcher removes the two files itself; when it never answered they are removed here.
    if (said === undefined) void launch($, ['remove', `${name}-base.json`, `${name}-mine.json`])

    return said
  } catch (error) {
    trace($, 'handing the record to the launcher', error)

    return undefined
  }
}

/**
 * Writes what the caller changed in a record it read with `readRecord`. The
 * record as it was read and as it is held now go to the launcher, which lays
 * the difference over the file as it is at that moment, under the lock it
 * shares with the board's server: a card taken back, a mark done or a note
 * written on the board meanwhile stays. A file that has become unreadable is
 * left as it is and the write fails with a RecordError. A lock held too long
 * or a write the system refused is tried twice more before it fails.
 *
 * `whole`: everything the caller holds is laid over the file, not only what
 * it changed since its read: each entry as it is held, keeping what the
 * board wrote on a decision; what the file alone has stays. For a write
 * after git put another branch's record on disk, when the record held is the
 * present's and the file is not.
 *
 * `must`: for a write after git has already acted (a fork made, a road
 * switched or merged), where a refusal would leave git and the record out of
 * step: when the launcher still refuses a file that is itself fine, the
 * record is written plainly, as below.
 *
 * Where the launcher gives no answer at all, the record in memory is laid
 * over the file here and written plainly, as before there was a launcher:
 * with no Python there is no board writing either. Still never over a file
 * that cannot be read.
 */
export async function writeRecord(
  $: EngineInterface,
  root: string,
  record: GameRecord,
  relative: string = RECORD_PATH,
  how: { whole?: boolean; must?: boolean } = {},
): Promise<void> {
  const path = recordPath(root, relative)
  const base = bases.get(record) ?? JSON.stringify(emptyRecord())
  const mine = JSON.stringify(record)
  const whole = how.whole === true
  let said = await handOver($, root, path, base, mine, whole)
  for (let again = 0; again < 2 && said !== undefined && said.ok !== true && (said.why === 'busy' || said.why === 'write'); again += 1) {
    await pause($)
    said = await handOver($, root, path, base, mine, whole)
  }
  if (said?.ok === true) {
    bases.set(record, mine)

    return
  }
  if (said !== undefined) {
    const why: Trouble = said.why === 'unreadable' ? 'unreadable' : said.why === 'busy' ? 'busy' : 'write'
    if (why === 'unreadable' || !how.must) throw new RecordError(why)
  }

  let text = ''
  if (await $.fs.exists(path)) {
    try {
      text = await $.fs.read(path)
    } catch {
      throw new RecordError('unread')
    }
  }
  if (text.trim() !== '') {
    const disk = parseRecord(text)
    if (!disk) throw new RecordError('unreadable')
    mergeInto(record, disk)
  }
  await $.fs.write(path, `${JSON.stringify(record, null, 2)}\n`)
  remember(record)
}

export const SIDE_PACK = 'side'

/** The side world: world 0, never finished, where decisions that belong to no stage of a world go, kept by month. */
export function isSideRun(run: GameRun): boolean {
  return run.pack === SIDE_PACK || run.world === 0
}

/** The run in progress: the last world not finished, if any; the side world never counts as open. */
export function openRun(record: GameRecord): GameRun | undefined {
  for (let i = record.runs.length - 1; i >= 0; i -= 1) {
    const run = record.runs[i]
    if (run && run.finishedAt === null && !isSideRun(run)) return run
  }

  return undefined
}

/** The last world run, finished or not; never the side world. */
export function lastWorldRun(record: GameRecord): GameRun | undefined {
  for (let i = record.runs.length - 1; i >= 0; i -= 1) {
    const run = record.runs[i]
    if (run && !isSideRun(run)) return run
  }

  return undefined
}

/** The side world, made on first use. */
export function sideRun(record: GameRecord, target: string, now: string): GameRun {
  const had = record.runs.find(isSideRun)
  if (had) return had
  const run: GameRun = {
    id: `${target}/side`,
    target,
    pack: SIDE_PACK,
    world: 0,
    startedAt: now.slice(0, 10),
    finishedAt: null,
    levels: {},
    decisions: [],
  }
  record.runs.push(run)

  return run
}

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

/** The side world's stage for a time: one per month, `0-YYYYMM`. */
export function monthLevel(at: string): string {
  return `0-${at.slice(0, 4)}${at.slice(5, 7)}`
}

export function monthTitle(at: string): string {
  return `${MONTHS[Number(at.slice(5, 7)) - 1] ?? at.slice(5, 7)} ${at.slice(0, 4)}`
}

function hasStage(run: GameRun, level: string): boolean {
  return level !== '' && ((run.plan ?? []).some(one => one.level === level) || run.levels[level] !== undefined)
}

export type Routed = { run: GameRun; level: string; levelTitle?: string }

/** Whether a world of that number is in the record (finished or not); the side world never counts. */
export function hasWorld(record: GameRecord, world: number): boolean {
  return world > 0 && record.runs.some(one => !isSideRun(one) && one.world === world)
}

/** The side world's stage for now: where a decision goes that belongs to no stage of a world. */
export function sideRoute(record: GameRecord, target: string, now: string): Routed {
  return { run: sideRun(record, target, now), level: monthLevel(now), levelTitle: monthTitle(now) }
}

/**
 * Where a decision named for `world` and `level` goes, by topic: the open world
 * when it is the one named; a world (even finished) when the decision names one
 * of its stages; the side world otherwise, on this month's stage. A world not
 * in the record goes to the side world too: a card never opens a world by
 * naming a number (only `/game on` and a first card that names its pack do).
 */
export function routeDecision(record: GameRecord, target: string, world: number, level: string, now: string): Routed {
  if (world > 0) {
    const open = openRun(record)
    if (open && open.world === world) return { run: open, level }
    const named = record.runs.find(one => !isSideRun(one) && one.world === world)
    if (named && hasStage(named, level)) return { run: named, level }
  }

  return sideRoute(record, target, now)
}

/** The open run when it is `world`; else a new run for `world`, appended to the record. */
export function ensureRun(record: GameRecord, target: string, pack: string, world: number, now: string): GameRun {
  const open = openRun(record)
  if (open && open.world === world) return open
  const taken = new Set(record.runs.map(one => one.id))
  let id = `${target}/world-${world}`
  for (let n = 2; taken.has(id); n += 1) id = `${target}/world-${world}-${n}`
  const run: GameRun = {
    id,
    target,
    pack,
    world,
    startedAt: now.slice(0, 10),
    finishedAt: null,
    levels: {},
    decisions: [],
  }
  record.runs.push(run)

  return run
}

/**
 * The id a chat decision takes on a level: the one wanted while no card
 * holds it there (an earlier note of the same name is the same decision,
 * said again); else that id with `-note` after it, and a number when that
 * is a card's too. A note never takes the place of a card's answer.
 */
export function noteId(run: GameRun, level: string, wanted: string): string {
  const heldByCard = (id: string) => run.decisions.some(one => one.level === level && one.id === id && !isChatDecision(one))
  if (!heldByCard(wanted)) return wanted
  for (let n = 1; ; n += 1) {
    const id = `${wanted}-note${n > 1 ? `-${n}` : ''}`
    if (!heldByCard(id)) return id
  }
}

/** An id no decision of the level holds: the one wanted, else with a number after it. */
function freeId(run: GameRun, level: string, wanted: string): string {
  const isHeld = (id: string) => run.decisions.some(one => one.level === level && one.id === id)
  if (!isHeld(wanted)) return wanted
  for (let n = 2; ; n += 1) if (!isHeld(`${wanted}-${n}`)) return `${wanted}-${n}`
}

export function addDecision(run: GameRun, decision: GameDecision, levelTitle?: string, count?: number): void {
  let at = run.decisions.findIndex(one => one.level === decision.level && one.id === decision.id)
  const held = at >= 0 ? run.decisions[at] : undefined
  if (held && isChatDecision(held) !== isChatDecision(decision)) {
    // A card and a note of one name on one level are two decisions, and neither takes the other's place. The note
    // is the one that goes under an id of its own: the note arriving, or the one standing where a card arrives.
    if (isChatDecision(held)) held.id = freeId(run, held.level, `${held.id}-note`)
    else decision.id = noteId(run, decision.level, decision.id)
    at = run.decisions.findIndex(one => one.level === decision.level && one.id === decision.id)
  }
  if (at >= 0) {
    // An answer given again is a new entry in the old one's place: the notes written on the old one on the board,
    // its place in the queue and the mark that its work was done go over to it.
    const before = run.decisions[at] as GameDecision
    for (const field of BOARD_FIELDS) {
      if (decision[field] === undefined && before[field] !== undefined) (decision as Record<string, unknown>)[field] = before[field]
    }
    run.decisions[at] = decision
  } else run.decisions.push(decision)
  // A decision that lands after the world was applied joins it without reopening a level.
  if (run.levels[decision.level] !== 'done') run.levels[decision.level] = run.finishedAt !== null ? 'done' : 'open'
  if (levelTitle) run.levelTitles = { ...(run.levelTitles ?? {}), [decision.level]: levelTitle }
  if (count) run.levelCounts = { ...(run.levelCounts ?? {}), [decision.level]: count }
}

/**
 * Takes back the last card answered (by hand or by auto-pilot; never a chat
 * decision or a skipped card) and returns it, or undefined when there is none.
 * The level's open flag goes only when no decision of that level remains.
 */
export function dropLast(run: GameRun): GameDecision | undefined {
  for (let i = run.decisions.length - 1; i >= 0; i -= 1) {
    const one = run.decisions[i]
    if (!one || isChatDecision(one) || isSkipped(one)) continue
    run.decisions.splice(i, 1)
    if (run.levels[one.level] === 'open' && !run.decisions.some(left => left.level === one.level)) delete run.levels[one.level]

    return one
  }

  return undefined
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Whether a level's title names the boss: the word "boss", or the universe's own word for it. */
function isBossTitle(title: string): boolean {
  if (/\bboss\b/i.test(title)) return true
  const own = words().boss.trim()

  return own !== '' && own.toLowerCase() !== 'boss' && new RegExp(`\\b${escapeRegExp(own)}\\b`, 'i').test(title)
}

function levelOrder(a: string, b: string): number {
  const [aw, al, ar] = parseLevel(a)
  const [bw, bl, br] = parseLevel(b)

  return aw - bw || al - bl || ar.localeCompare(br)
}

/**
 * Every level of a run in order: the pack's plan first, then any level the
 * cards added, each with its title, count, answers and state. The current
 * level is the first not done with cards still to answer, or the first ahead.
 */
export function overviewOf(run: GameRun): LevelView[] {
  const ids = new Set<string>()
  for (const one of run.plan ?? []) ids.add(one.level)
  for (const level of Object.keys(run.levels)) ids.add(level)
  for (const one of run.decisions) ids.add(one.level)
  const ordered = [...ids].sort(levelOrder)
  const last = ordered[ordered.length - 1]

  const views: LevelView[] = ordered.map(level => {
    const planned = (run.plan ?? []).find(one => one.level === level)
    const title = run.levelTitles?.[level] ?? planned?.title ?? ''
    const count = run.levelCounts?.[level] ?? planned?.count
    const decisions = run.decisions.filter(one => one.level === level && !isChatDecision(one) && !isSkipped(one))
    const chat = run.decisions.filter(one => one.level === level && isChatDecision(one))
    const skipped = run.decisions.filter(one => one.level === level && isSkipped(one))
    const isBoss = isBossTitle(title) || (run.plan !== undefined && run.plan.length > 0 && level === last)
    const isDone = isSideRun(run)
      ? level !== monthLevel(new Date().toISOString())
      : run.finishedAt !== null || run.levels[level] === 'done' || (count !== undefined && decisions.length >= count)
    const state: LevelView['state'] = isDone ? 'done' : decisions.length > 0 ? 'open' : 'ahead'

    return { level, title, count, decided: decisions.length, state, isBoss, decisions, chat, skipped }
  })

  const current = views.find(one => one.state === 'open') ?? views.find(one => one.state === 'ahead')
  if (current && run.finishedAt === null && !isSideRun(run)) current.state = 'current'

  return views
}

/**
 * Whether the run's review was answered: its boss card got an answer, and no
 * card was answered since. A plan that ends in a boss level says only that a
 * review is due, not that it happened.
 */
export function hasCastle(run: GameRun): boolean {
  return run.boss !== undefined && typeof run.boss.answer === 'string' && run.boss.answer !== ''
}

/** One summary line per level, the form a changelog takes. */
export function summaryLines(run: GameRun, date: string, relative: string = RECORD_PATH): string[] {
  return overviewOf(run)
    .filter(one => one.decisions.length > 0 || one.chat.length > 0)
    .map(({ level, title, decisions, chat }) => {
      const answers = [
        ...decisions.map(one => `${one.id}=${one.answer}`),
        ...chat.map(one => `${one.id}=${one.answer} (chat)`),
      ].join('; ')
      const name = title ? ` (${title.toLowerCase()})` : ''

      return `- ${date} [decision] World ${run.world} level ${level}${name}: ${answers}. Record: ${relative}`
    })
}

function fitText(text: string, max: number): string {
  const flat = text.replace(/\s+/g, ' ').trim()

  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat
}

/** The status as text: one line per level, the answers under the levels played. */
export function statusText(record: GameRecord): string {
  const run = openRun(record) ?? lastWorldRun(record)
  if (!run) return 'No run yet. Start one with `/game on <pack>`.'
  const views = overviewOf(run)
  const state = run.finishedAt ? `finished ${run.finishedAt}` : 'in progress'
  const lines = [`**World ${run.world}** · ${run.pack} · ${state} · ${run.decisions.length} decisions`]
  if (views.length === 0) lines.push('No level started yet.')
  for (const view of views) {
    const mark = view.state === 'done' ? '●' : view.state === 'current' ? '▶' : view.state === 'open' ? '◐' : '○'
    const progress = view.count !== undefined ? `${view.decided}/${Math.max(view.count, view.decided)}` : `${view.decided}`
    const name = view.title ? ` ${view.title}` : ''
    lines.push(`${mark} **${view.level}**${name} · ${progress}${view.isBoss ? ' · boss' : ''}`)
    for (const one of view.decisions) lines.push(`    ${fitText(one.title, 32)} → ${fitText(one.answer, 48)}${one.via === 'auto' ? ' _(auto)_' : ''}`)
    for (const one of view.chat) lines.push(`    ${fitText(one.title, 32)} → ${fitText(one.answer, 48)} _(chat)_`)
    for (const one of view.skipped) lines.push(`    ${fitText(one.title, 32)} → skipped, to present again`)
  }
  if (run.finishedAt === null) {
    const next = nextCardOf(run)
    const ahead = views.find(one => one.state !== 'done')
    lines.push(next ? `Next: ${next.level} ${next.title}` : ahead ? `Next: level ${ahead.level}${ahead.title ? ` ${ahead.title}` : ''}` : 'Next: the boss review')
  }

  return lines.join('\n')
}

/** What the model reads to resume: every answer of the run, one per line. */
export function resumeContext(record: GameRecord): string {
  const run = openRun(record)
  if (!run) return 'No open run.'
  const lines = run.decisions.map(one => `${one.level}/${one.id} (${one.title}): ${one.answer}${one.via === 'auto' ? ' [auto-pilot]' : ''}`)
  const ahead = overviewOf(run)
    .filter(one => one.state !== 'done')
    .map(one => `${one.level}${one.title ? ` ${one.title}` : ''}${one.count ? ` (${one.count} cards)` : ''}`)

  const next = nextCardOf(run)

  return [
    `Open run: world ${run.world}, pack ${run.pack}, target ${run.target}.`,
    ...lines,
    ahead.length > 0 ? `Levels not done: ${ahead.join(', ')}.` : 'Every level is done.',
    next ? `Next: present card ${next.level}/${next.id} (${next.title}), with no text before it.` : ahead.length > 0 ? `Next: the first card of level ${ahead[0]}.` : 'Next: the boss review, or /game on for a new world.',
  ].join('\n')
}
