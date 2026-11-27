// Checkpoints: save points on a stage. A save point is a snapshot of the
// project's folder kept aside, under a ref of Siui's own: the branch does not
// move and the list of changes stays as it is. The board's server returns the
// folder's files to one on its own, keeping what was there as a git stash
// entry. Only the end of a world commits to the branch, as the person chose.
// Forks make two branches from a commit, roads a and b, one on disk at a
// time; the castle merges the road kept and tags the other.
//
// What a save point or such a commit takes is bounded: the project's folder
// alone, though the repository may be larger; the files git tracks, and new
// ones only when the person agreed (`all`); never a file whose name looks
// like a secret; nothing at all in the middle of a merge or a rebase.

import type { EngineInterface } from 'claude-code'

import { CHAT_PATH } from './chat'
import { join, launch } from './paths'
import { timeSuffix } from './record'

/** How a save point treats files git does not know yet: all of them, or only the files it tracks. */
export type SaveMode = 'all' | 'tracked'

/** Names that look like secrets: a save point never adds one; `git add` it by hand when it belongs in the repository. */
const SECRET_LIKE = new RegExp(
  [
    '(^|/)\\.env($|[._-])|(^|/)\\.envrc$|\\.env$',
    '\\.(pem|key|p12|pfx|jks|keystore|kdbx|ppk|tfvars|tfstate|kubeconfig)$|\\.tfstate\\.backup$|\\.tfvars\\.json$',
    '(^|/)id_(rsa|dsa|ecdsa|ed25519)[^/]*$',
    '(^|/)\\.(npmrc|pypirc|netrc|git-credentials|htpasswd|pgpass|dockercfg)$|(^|/)\\.docker/config\\.json$|(^|/)kubeconfig$',
    '(^|/)\\.?(credentials?|secrets?)(\\.(json|ya?ml|toml|ini|env|txt|xml|properties|cfg|conf|csv))?$',
    '(^|/)client[-_]secret[^/]*\\.(json|ya?ml|p12|pem|key|txt)$|(^|/)[^/]*service[-_]?account[^/]*\\.(json|p12|pem|key)$',
  ].join('|'),
  'i',
)
/** What the list above would take but is made to be shared: a sample of an env file, a public key. */
const SHARED_LIKE = /(^|\/)\.env[._-](example|sample|template|dist|defaults?)$|(^|\/)(example|sample|template)[^/]*\.env$|\.pub$/i

export function looksSecret(path: string): boolean {
  return SECRET_LIKE.test(path) && !SHARED_LIKE.test(path)
}

export type GitResult = { exitCode: number; stdout: string; stderr: string }

/**
 * Whether the person has a git identity of their own, read once per module
 * load: the fallback identity is added only when `git config user.name` is
 * empty, so their commits stay theirs. A hot reload reads it again.
 */
let hasOwnIdentity: boolean | undefined

async function identityArguments($: EngineInterface, root: string): Promise<string[]> {
  if (hasOwnIdentity === undefined) {
    try {
      const ran = await $.process.run(['git', 'config', 'user.name'], { cwd: root, timeoutMs: 10_000 })
      hasOwnIdentity = ran.exitCode === 0 && ran.stdout.trim() !== ''
    } catch {
      hasOwnIdentity = false
    }
  }

  return hasOwnIdentity ? [] : ['-c', 'user.name=siui', '-c', 'user.email=siui@local']
}

/** Runs git in the project; signing is off so a checkpoint never waits on a key or a passphrase. */
export async function git($: EngineInterface, root: string, args: readonly string[]): Promise<GitResult> {
  try {
    const identity = await identityArguments($, root)
    const ran = await $.process.run(['git', '-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false', ...identity, ...args], {
      cwd: root,
      timeoutMs: 60_000,
      // In English, whatever the person's language: what git says is read here ("nothing to commit"). The engine
      // sets these over the host's own environment (ProcessRunInit.env), so PATH and HOME stay.
      env: { LANGUAGE: 'en', LC_MESSAGES: 'C' },
    })

    return { exitCode: ran.exitCode, stdout: ran.stdout.trim(), stderr: ran.stderr.trim() }
  } catch (error) {
    return { exitCode: 1, stdout: '', stderr: String(error) }
  }
}

/** The files a save point would add: not tracked, not ignored, under the project's folder; secret-looking names first. */
export async function newFiles($: EngineInterface, root: string): Promise<string[]> {
  const listed = await git($, root, ['ls-files', '--others', '--exclude-standard', '-z', '--', '.'])
  if (listed.exitCode !== 0) return []
  const paths = listed.stdout.split('\0').filter(one => one !== '')

  return [...paths.filter(looksSecret), ...paths.filter(one => !looksSecret(one))]
}

/** What git is in the middle of, which a commit now would end wrongly: a merge, a rebase, a pick, a revert; '' when nothing. */
export async function busyWith($: EngineInterface, root: string): Promise<string> {
  const dir = await git($, root, ['rev-parse', '--absolute-git-dir'])
  if (dir.exitCode !== 0 || dir.stdout === '') return ''
  const marks: Array<[string, string]> = [
    ['MERGE_HEAD', 'a merge'],
    ['rebase-merge', 'a rebase'],
    ['rebase-apply', 'a rebase'],
    ['CHERRY_PICK_HEAD', 'a cherry-pick'],
    ['REVERT_HEAD', 'a revert'],
    ['BISECT_LOG', 'a bisect'],
  ]
  for (const [name, what] of marks) {
    if (await $.fs.exists(join(dir.stdout, name))) return what
  }

  return ''
}

/**
 * Commits the project's folder: the files git tracks, and with `all` the new
 * ones too, except any whose name looks like a secret; never the chat log.
 * The commit is of this folder alone: in a larger repository the other
 * folders, and what is staged there, stay as they are. Refused in the middle
 * of a merge or a rebase, which such a commit would conclude. Resolves the
 * secret-looking files left out, or an error line; nothing to commit is no
 * error.
 */
export async function commitFolder(
  $: EngineInterface,
  root: string,
  message: string,
  mode: SaveMode,
): Promise<{ leftOut: string[] } | { error: string }> {
  const busy = await busyWith($, root)
  if (busy !== '') return { error: `git is in the middle of ${busy}; finish it first` }
  // A folder with nothing git tracks has nothing for these to match: that is no error.
  const nothing = /nothing to commit|nothing added|no changes added|did not match any file/i
  // The chat log's path is kept out only as a file: aimed at a folder it would leave that folder out of every commit.
  let aside = keptOut
  try {
    if (logPath !== '' && (await $.fs.exists(join(root, logPath))) && (await $.fs.stat(join(root, logPath))).kind !== 'file') aside = []
  } catch {
    // not there, or not to be read: nothing of it to commit either
  }
  // git refuses an add that names something it ignores, even to leave it out: the log by its path, and the
  // archives' pattern when their whole folder is ignored (any name in it then is, a made-up one too). What git
  // ignores it cannot take, so each is named only while git could take it.
  if (logPath !== '' && aside.length > 0) {
    const cut = logPath.lastIndexOf('/')
    const probe = `${cut > 0 ? logPath.slice(0, cut + 1) : ''}.siui-no-such-file`
    if ((await git($, root, ['check-ignore', '-q', '--', logPath])).exitCode === 0) aside = aside.filter(one => !one.startsWith(':(exclude,literal)'))
    if ((await git($, root, ['check-ignore', '-q', '--', probe])).exitCode === 0) aside = aside.filter(one => !one.startsWith(':(exclude,glob)'))
  }
  let leftOut: string[] = []
  let add = ['add', '-u', '--', '.', ...aside]
  if (mode === 'all') {
    leftOut = (await newFiles($, root)).filter(looksSecret)
    // Past forty such files they are no longer a few keys to step around: only tracked files are taken.
    if (leftOut.length <= 40) add = ['add', '-A', '--', '.', ...aside, ...leftOut.map(one => `:(exclude,literal)${one}`)]
  }
  const added = await git($, root, add)
  if (added.exitCode !== 0 && !nothing.test(`${added.stdout}\n${added.stderr}`)) return { error: added.stderr.split('\n')[0] || 'git add failed' }
  const committed = await git($, root, ['commit', '-q', '-m', message, '--', '.', ...aside])
  if (committed.exitCode !== 0 && !nothing.test(`${committed.stdout}\n${committed.stderr}`)) {
    return { error: committed.stderr.split('\n')[0] || 'the commit failed' }
  }

  return { leftOut }
}

/**
 * The pathspecs that keep the chat log and its dated archives out of every
 * commit made here, whether git tracks them or not: the log holds the
 * person's prompts, and a repository can ship one already tracked. Set from
 * the configuration when it is read.
 */
let keptOut: string[] = []
let logPath = ''

export function keepOutOfCommits(chatLog: string): void {
  const log = chatLog.replace(/^\.?\//, '')
  // The configuration takes only a name ending in .jsonl; anything else here is kept out of nothing.
  if (!log.endsWith('.jsonl')) {
    keptOut = []
    logPath = ''

    return
  }
  logPath = log
  keptOut = [`:(exclude,literal)${log}`, `:(exclude,glob)${log.replace(/\.jsonl$/, '').replace(/[*?[\]\\]/g, '\\$&')}-*.jsonl`]
}
keepOutOfCommits(CHAT_PATH)

/** Whether a name read from the record is a plain branch name, never an option: `main`, `feature/x`, `fork/2-2-a`. */
export function isBranchName(name: unknown): name is string {
  return typeof name === 'string' && /^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$/.test(name) && !name.includes('..')
}

/** Whether a fork read from the record names its own two roads and a plain base: what goes to git is checked first. */
function isSoundFork(fork: RunFork): boolean {
  return (
    /^\d+-\d+$/.test(fork.level) &&
    isBranchName(fork.base) &&
    fork.branches?.a === `fork/${fork.level}-a` &&
    fork.branches?.b === `fork/${fork.level}-b` &&
    (fork.onDisk === 'a' || fork.onDisk === 'b')
  )
}
const UNSOUND = 'the record names this fork with a branch that is not one of its own'


/**
 * Takes a save point through the launcher, which holds the one tested way to
 * do it, the board's own. `aside` keeps a snapshot of the folder under a ref
 * of Siui's own and leaves the branch, the index and the list of changes as
 * they are. `commit` commits the folder to the branch: the end of a world.
 * Resolves the commit, the branch and the files left out, or an error line.
 */
export async function savePoint(
  $: EngineInterface,
  root: string,
  run: string,
  chatLog: string,
  title: string,
  mode: SaveMode,
  how: 'aside' | 'commit',
): Promise<{ commit: string; branch: string; leftOut: string[] } | { error: string }> {
  try {
    const ran = await launch($, ['save', root, run, chatLog, mode, how, title], 120_000)
    const last = ran.stdout.trim().split('\n').pop() ?? ''
    const made = JSON.parse(last === '' ? '{}' : last) as { error?: unknown; commit?: unknown; branch?: unknown; leftOut?: unknown }
    if (typeof made.error === 'string' && made.error !== '') return { error: made.error }
    if (typeof made.commit !== 'string' || !/^[0-9a-f]{7,64}$/.test(made.commit)) return { error: 'the save point was not made' }

    return {
      commit: made.commit,
      branch: typeof made.branch === 'string' && made.branch !== '' ? made.branch : 'HEAD',
      leftOut: Array.isArray(made.leftOut) ? made.leftOut.filter((one): one is string => typeof one === 'string') : [],
    }
  } catch (error) {
    return { error: String(error) }
  }
}

/** Commits the project's folder as a checkpoint, for a fork's start; resolves the commit, the branch and the files left out, or an error line. */
export async function saveCheckpoint(
  $: EngineInterface,
  root: string,
  title: string,
  mode: SaveMode,
): Promise<{ commit: string; branch: string; leftOut: string[] } | { error: string }> {
  const inside = await git($, root, ['rev-parse', '--is-inside-work-tree'])
  if (inside.exitCode !== 0) return { error: 'not a git repository' }
  const committed = await commitFolder($, root, `Checkpoint: ${title}`, mode)
  if ('error' in committed) return committed
  const sha = await git($, root, ['rev-parse', 'HEAD'])
  const branch = await git($, root, ['rev-parse', '--abbrev-ref', 'HEAD'])
  if (sha.exitCode !== 0) return { error: 'no commit to point at' }

  return { commit: sha.stdout, branch: branch.stdout || 'HEAD', leftOut: committed.leftOut }
}

/** A fork at a stage: two roads, a and b, each a branch from one checkpoint; one on disk at a time. */
export type RunFork = {
  level: string
  at: string
  base: string
  checkpoint: string
  branches: { a: string; b: string }
  onDisk: 'a' | 'b'
  /** Set by the castle: the road merged into the base, or both kept. */
  merged?: 'a' | 'b' | 'both'
  /** The tag that keeps the road not taken. */
  tag?: string
}

/** The branch checked out, or 'HEAD' when the tree is detached (or git says nothing). */
export async function currentBranch($: EngineInterface, root: string): Promise<string> {
  const branch = await git($, root, ['rev-parse', '--abbrev-ref', 'HEAD'])

  return branch.exitCode === 0 && branch.stdout !== '' ? branch.stdout : 'HEAD'
}

/** Forks a stage: a checkpoint, then branches fork/<level>-a and -b at it; road a goes on disk. */
export async function forkRoads($: EngineInterface, root: string, level: string, mode: SaveMode): Promise<RunFork | { error: string }> {
  const base = await currentBranch($, root)
  // A detached tree has no base to merge back into: the fork would have nowhere to end.
  if (base === 'HEAD') return { error: 'the tree is detached (no branch checked out); check out a branch first' }
  if (/^fork\//.test(base)) return { error: `already on a road (${base}); merge it first` }
  const saved = await saveCheckpoint($, root, `Fork at ${level}`, mode)
  if ('error' in saved) return saved
  const branches = { a: `fork/${level}-a`, b: `fork/${level}-b` }
  for (const name of [branches.a, branches.b]) {
    const made = await git($, root, ['branch', name, saved.commit])
    if (made.exitCode !== 0) return { error: made.stderr.split('\n')[0] || `could not make ${name}` }
  }
  const switched = await git($, root, ['switch', '-q', branches.a])
  if (switched.exitCode !== 0) return { error: switched.stderr.split('\n')[0] || 'could not switch to road a' }

  return { level, at: new Date().toISOString(), base, checkpoint: saved.commit, branches, onDisk: 'a' }
}

/**
 * The road the project stands on, as git says: the record's `onDisk` is what
 * the plugin last did, and the person may have checked out something else
 * since. On neither road, nothing may be committed in the fork's name: the
 * commit would land on whatever branch is there, their own `main` included.
 */
export async function roadOnDisk($: EngineInterface, root: string, fork: RunFork): Promise<'a' | 'b' | { error: string }> {
  if (!isSoundFork(fork)) return { error: UNSOUND }
  const here = await currentBranch($, root)
  if (here === fork.branches.a) return 'a'
  if (here === fork.branches.b) return 'b'
  // The branch is named only when it is a plain name: what git says is the repository's text.
  const where = here === 'HEAD' ? 'no branch (a detached commit)' : isBranchName(here) && here.length <= 60 ? `the branch ${here}` : 'another branch'

  return { error: `the project is on ${where}, not on a road of the fork at ${fork.level}; check out ${fork.branches[fork.onDisk]} first` }
}

/** Switches to the other road: what is on disk is committed first, on the road the project stands on. */
export async function switchRoad($: EngineInterface, root: string, fork: RunFork, road: 'a' | 'b', mode: SaveMode): Promise<{ error: string } | { ok: true; wasThere: boolean }> {
  const here = await roadOnDisk($, root, fork)
  if (typeof here !== 'string') return here
  if (here === road) return { ok: true, wasThere: true }
  const kept = await commitFolder($, root, `Road ${here} of ${fork.level}: before switching`, mode)
  if ('error' in kept) return kept
  const switched = await git($, root, ['switch', '-q', fork.branches[road]])
  if (switched.exitCode !== 0) return { error: switched.stderr.split('\n')[0] || `could not switch to road ${road}` }

  return { ok: true, wasThere: false }
}

/** The tag that keeps a road not taken, dated so a second fork of the stage never overwrites an earlier one's. */
function roadTag(level: string, road: 'a' | 'b', iso: string): string {
  return `forks/${level}-${road}-${iso.slice(0, 10).replace(/-/g, '')}-${timeSuffix(iso)}`
}

/**
 * Merges the kept road into the base with a merge commit; the other road is
 * tagged forks/<level>-<road>-<date-time> and its branch deleted. With `both`,
 * road a is merged and road b kept as a branch and a tag.
 */
export async function mergeRoads(
  $: EngineInterface,
  root: string,
  fork: RunFork,
  keep: 'a' | 'b' | 'both',
  mode: SaveMode,
): Promise<{ tag: string; merged: 'a' | 'b' | 'both' } | { error: string }> {
  const here = await roadOnDisk($, root, fork)
  if (typeof here !== 'string') return here
  const before = await commitFolder($, root, `Road ${here} of ${fork.level}: before the merge`, mode)
  if ('error' in before) return before
  const kept: 'a' | 'b' = keep === 'b' ? 'b' : 'a'
  const other: 'a' | 'b' = kept === 'a' ? 'b' : 'a'
  const toBase = await git($, root, ['switch', '-q', fork.base])
  if (toBase.exitCode !== 0) return { error: toBase.stderr.split('\n')[0] || `could not switch to ${fork.base}` }
  const merged = await git($, root, ['merge', '--no-ff', '-q', '-m', `Merged road ${kept} of ${fork.level}`, fork.branches[kept]])
  if (merged.exitCode !== 0) {
    await git($, root, ['merge', '--abort'])
    await git($, root, ['switch', '-q', fork.branches[here]])
    return { error: merged.stderr.split('\n')[0] || merged.stdout.split('\n')[0] || 'the merge failed' }
  }
  const tag = roadTag(fork.level, other, new Date().toISOString())
  const tagged = await git($, root, ['tag', tag, fork.branches[other]])
  // The merge is done either way; when the tag failed the other road's branch stays, so nothing is lost.
  const keptAs = tagged.exitCode === 0 ? tag : fork.branches[other]
  await git($, root, ['branch', '-D', fork.branches[kept]])
  if (keep !== 'both' && tagged.exitCode === 0) await git($, root, ['branch', '-D', fork.branches[other]])

  return { tag: keptAs, merged: keep }
}
