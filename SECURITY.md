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
- **What it writes.** In a project: `.claude/decisions.json`, the chat log, the exports
  and `.claude/siui.json`, and only while game mode is on; save points and forks are
  kept in the project's own git. Outside it: runtime files under `~/.cache/siui/` (on
  Windows `%LOCALAPPDATA%\siui\`).
- **What it runs.** `python` for the board and `git` for save points and forks. A file
  opened from the board goes to your editor; the board never runs a file.
- **What a project's files can do.** Nothing: the record, a card and a universe file are
  drawn as text and never as markup, and a prompt the board sends to the chat carries
  ids, never words taken from a file.

## Known limits

- Siui is for one person on one machine. A record shared by a team is not supported.
- `SIUI_KEEP_KEY=1` keeps one key across starts. Use it only on a machine that is yours
  alone.
- The plugin API of Claude Code is early-access. See the README for the versions tested.
