# Changelog

Every release of Siui, newest first. Versions are plain numbers, and so are the tags.

## Unreleased

The two findings 1.3.0 left open are closed here.

### Security

- A file outside the project that the record names as a source is opened in your editor
  only after you said yes to its whole path. A click alone opened it before. This was the
  last open security finding of the review.

### Changed

- Labels say their parts with a colon and commas: "World 3: page-shape", "4 cards
  answered, 1 ahead, 4 open". The chains of middle dots are gone from what you read;
  tooltips and exports are as they were.
- The ten other themed universes wear the plain world icons too. Each drew one motif
  nine times with a small badge, and at the size of the strip no kind could be told from
  another. Their own look stays in the tiles, the marks, the words and the colours.

### Fixed

- A question on the board that was put again before the browser had reported the closing
  of the one before took that late report for its own answer, a no; the yes that followed
  did nothing. A question now ignores a closing that is not its own.
- A machine that went to sleep at one point of the wait for a card's answer woke to the
  card sent back to the chat. A sleep is now seen wherever it begins, by the wait and by
  the board server's watchdog.

## 1.3.0 (2026-11-30)

The release that closes the review of November 2026: its findings on security, data
safety, behaviour, tests and design are addressed, but for the two under "Still open".

### The board's new look

- One accent colour, a quiet green for done, warm greys. Every text holds its contrast
  in light and in dark, in all twelve universes.
- Atkinson Hyperlegible Next ships with the plugin and is the board's typeface; the Aa
  button switches to the system's own. No text is smaller than 13 px.
- The world in hand comes first: a strip of worlds, the map, the stage, the step. The
  roadmap is last; finished and abandoned worlds fold into one chip.
- An empty board says what a world is and has one button to start one.
- Narrow windows and phones show the whole board in one column, the card first.
- Keyboard and screen readers: worlds, stages and blocks are buttons, focus stays put
  when a section is drawn again, a new card is announced.
- Fifteen world icons in one colour, matched to a world by the words of its pack's name.
- Each themed universe keeps its own colour for what is finished. The Software
  universe's icons are redrawn. Six universes gained their status words and their voice.
- An article on eye comfort: [docs/eye-comfort.md](docs/eye-comfort.md).

### Behaviour

- A question typed on a card (`?`) is answered and the card comes back.
- Stop on an info card or on the boss ends the turn.
- One board per project path, and a card belongs to the session that asked: two sessions
  no longer take each other's cards.
- Number keys answer only a card that is in view.
- A decision's Output shows the turn it was answered in, or says why there is none.
- An answer once given is never lost, whatever fails after it.

### Fixed

- `/siui on <pack>` and `/siui back` now reach the chat. The engine refuses a prompt sent
  from inside a command, and the refusal went unheard.
- After `/siui on` with no task the board says idle, not working.
- A world picked on the roadmap is brought into view.
- A section that fails to draw is reported on the bar at once.
- With reduced motion, the page moves to a place at once and no longer glides there.
- The board's server starts at once on macOS.

### Under the hood

- Tests: 153 for the server, the page and the record's file, on Linux, Windows and macOS
  at every push; 69 for the plugin's hooks, on Linux.
- What the page keeps in the browser moved from `game-board.*` to `siui.*`; choices
  already made are carried over.

### Still open

- A file outside the project that the record names as a source can be opened in your
  editor from the board, on a click. It is never run, and a path on another machine is
  never opened.
- Some labels still chain their parts with middle dots.
- Not yet proven: a full Claude Code session on a Mac, and use by people other than the
  author.

## 1.2.2-beta (2026-11-29)

Keeping work safe.

- The record's two writers, the plugin and the board, share one lock. Each writes only
  what it changed, so neither takes the other's work.
- A record that cannot be read is never overwritten. The board and the chat say so.
- What the board wrote on a decision stays when its card is answered again.
- The page draws the card first, and a section that fails takes nothing else with it.
  A note half written and an open fold survive a redraw.

## 1.2.1 (2026-11-27)

Security and privacy, after an independent review.

- The board answers only to the holder of its key, a random value made anew at each
  start. A call from another site, or from another user on Linux, is refused.
- What a project's files say is drawn as text, never as markup. The page runs its own
  two scripts and nothing else.
- A file opened from the board goes to an editor or is shown in its folder. It is never
  run.
- A prompt the board writes for the chat carries ids, never a title; a pack is named by
  its path only when it lies in a place the plugin knows by itself.
- A save point is kept aside from your branch, asks once about new files and steps
  around anything that looks like a secret. A return brings the files back and keeps
  what was there.
- The plugin writes nothing into a project by itself while game mode is off. The chat
  log and the exports stay out of git.

## 1.2.0 (2026-11-18)

- Game mode can be switched off and on from the board.
- A Start button on a planned world.
- The server restarts itself when its code changes.
- A tour of the plugin as a GIF, and FEATURES.md.

## 1.1.0 (2026-11-16)

- Cost per decision, stage and world, on the board and in the exports.
- The model the chat runs and the session's usage show beside its state.
- Native Windows: one Python launcher in place of shell lines.
- A port that already answers is skipped.
- The tab reads "Siui | project", with a dot in front while a card waits.

## 1.0.0 (2026-10-27)

The first release: decision cards in Claude Code's own question dialog, levels and
worlds with a boss that applies them, the record in `.claude/decisions.json`, the local
board with its roadmap, maps and steps, checkpoints, forks, auto-pilot, exports and
twelve universes.
