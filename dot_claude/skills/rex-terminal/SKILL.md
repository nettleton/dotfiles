---
name: rex-terminal
description: Send commands to the terminal pane in a coding session running in the Rex terminal, via the rex CLI. Use when you need to run shell commands in the terminal pane, check command output, or interact with the terminal alongside the coding agent, and $CODING_SESSION_TERMINAL_REX_BLOCK is set.
user-invocable: true
allowed-tools: Bash(rex block send *), Bash(rex block send-key *), Bash(rex capture *), Bash(rex block call *), Bash(rex block focus *)
---

# Rex Terminal Pane (Coding Session)

When running inside a coding session in Rex, `$CODING_SESSION_TERMINAL_REX_BLOCK`
is the block ID of the terminal pane. (In kitty, use the `kitty-terminal` skill
and `$CODING_SESSION_TERMINAL_KITTY_WINDOW_ID` instead.)

Always pass the block explicitly with `-b`. A hook that runs in every Claude
Code session (`~/.claude/hooks/rex-session-guard.py`) refuses `rex capture`,
`send`, `send-key`, `block call`, `block stream` and terminal `rex do` actions
unless every target is `-b "$CODING_SESSION_TERMINAL_REX_BLOCK"` or a pane you
made yourself with `--label claude-<name>`: no other pane, no `-s`/`-w`/`-S`,
no Lua (`rex do -e`).

## Prerequisites

```bash
echo "$CODING_SESSION_TERMINAL_REX_BLOCK"
```

If empty, there is no Rex coding session terminal pane available.

## Sending Commands

`send` types the text without running it; press Enter with `send-key`:

```bash
rex block send -b "$CODING_SESSION_TERMINAL_REX_BLOCK" 'make test' &&
  rex block send-key -b "$CODING_SESSION_TERMINAL_REX_BLOCK" enter
```

Leave out the `send-key` to let the user review the command first. To press
other keys, such as interrupting a running command:

```bash
rex block send-key -b "$CODING_SESSION_TERMINAL_REX_BLOCK" ctrl+c
```

## Checking Terminal State

The terminal's working directory and its foreground program:

```bash
rex block call -b "$CODING_SESSION_TERMINAL_REX_BLOCK" pwd
rex block call -b "$CODING_SESSION_TERMINAL_REX_BLOCK" process
```

## Getting Terminal Output

The screen and scrollback (about 64 MiB of it), with trailing blank lines removed:

```bash
rex capture -b "$CODING_SESSION_TERMINAL_REX_BLOCK" --trim | tail -n 50
```

`--unwrap` joins lines the terminal wrapped. A full-screen program (an
editor, a pager) has no scrollback while it runs, so you only get its screen.

## Focus Control

```bash
rex block focus "$CODING_SESSION_TERMINAL_REX_BLOCK"
```

## Safety

- **Never** send destructive commands (deleting files, `git reset --hard`,
  etc.) without explicit user confirmation.
- Sent text is typed into whatever runs in the pane: if it isn't at a shell
  prompt, the text goes to that program. Check `process` first.
