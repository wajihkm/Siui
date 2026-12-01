# Security

## Reporting a problem

Report it in private, through GitHub: on the repository's **Security** tab, choose
**Report a vulnerability**. Say what you did, what happened and which version you ran.
Please do not open a public issue for a security problem.

There is one maintainer, who reads every report and answers as soon as possible. A fix
goes into the next release, and the changelog names it.

## What is supported

The latest release. Older releases get no fixes: update the plugin from its marketplace.

## What Siui does on your machine

- **The board is local.** Its server is the Python standard library, bound to 127.0.0.1.
  It answers only to the holder of a key that is made anew at each start and kept in a
  folder only you can read. A call from another website is refused.
- **Nothing leaves your machine.** The plugin and the board call no other machine. The page loads its typeface from the plugin's own files and nothing from
  anywhere else.
- **What it writes.** In a project's `.claude/` folder: `decisions.json`, the chat log,
  the exports, `siui.json` and two small `.gitignore` files that keep the log and the
  exports out of git; save points and forks are kept in the project's own git. By
  itself the plugin writes only while game mode is on. What you do on the board is
  written when you do it, mode on or off: a note, an export, a save point, the choice
  of a universe, a pack hidden or deleted. Outside the project: runtime files under
  `~/.cache/siui/` (on Windows `%LOCALAPPDATA%\siui\`).
- **What it runs.** `python` for the board and `git` for save points and forks. To show
  a file it runs your editor's `code` command, or the system's file manager when there
  is none; to open the board, the system's opener for a browser (`open`, `xdg-open`,
  `wslview`, PowerShell on Windows). The board never runs a file of a project.
- **What a project's files can do.** Nothing: the record, a card and a universe file are
  drawn as text and never as markup, and a prompt the board sends to the chat carries
  ids, never a title taken from a file.

## Known limits

- Siui is for one person on one machine. A record shared by a team is not supported.
- A file outside the project that the record names as a source is opened in your editor
  only after you said yes to its whole path. It is never run, and a path on another
  machine is never opened.
- `SIUI_KEEP_KEY=1` keeps one key across starts. Use it only on a machine that is yours
  alone.
- The plugin API of Claude Code is early-access. See the README for the versions tested.
