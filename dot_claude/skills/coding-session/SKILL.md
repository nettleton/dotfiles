---
name: coding-session
description: Manage and understand the coding session layout (kitty or Rex terminal). Use when the user asks about the coding session, its panes, or how to interact with nvim or the terminal from within the session.
disable-model-invocation: false
---

# Coding Session Layout

The `code-session` fish function transforms the current kitty tab, or Rex
window, into a three-pane coding layout:

```
+---------------------+---------------------+
|                     |                     |
|                     |       nvim          |
|   coding agent      |     (top right)     |
|   (left, full       |                     |
|    height)          +---------------------+
|                     |                     |
|                     |     terminal        |
|                     |   (bottom right)    |
+---------------------+---------------------+
```

## Usage

```fish
code-session                      # current dir, claude agent
code-session ~/project            # specific dir, claude agent
code-session ~/project amp        # specific dir, amp agent
```

## Environment Variables

When running inside a coding session, these variables are exported in the
agent's environment. Which set you have tells you the terminal: `$REX_BLOCK`
is set in Rex, `$KITTY_WINDOW_ID` in kitty.

| Variable | Value | Purpose |
|---|---|---|
| `CODING_SESSION_NVIM_SOCK` | kitty: `/tmp/nvim-<os_window_id>-<tab_id>.sock`; Rex: `/tmp/nvim-rex-<agent block uuid>.sock` | nvim RPC socket path |
| `CODING_SESSION_TERMINAL_KITTY_WINDOW_ID` | kitty window ID (integer) | kitty only: target for `kitty @ send-text` |
| `CODING_SESSION_TERMINAL_REX_BLOCK` | Rex block ID (`block:…`) | Rex only: target for `rex block send -b` |
| `CODING_SESSION_AGENT_REX_BLOCK`, `CODING_SESSION_NVIM_REX_BLOCK` | Rex block IDs | Rex only: the agent and nvim panes |
| `CODING_SESSION_NVIM_KITTY_WINDOW_ID` | kitty window ID | kitty only: the nvim pane |
| `EDITOR`, `VISUAL`, `GIT_EDITOR` | `cs-edit` | edit in the session's nvim (see below) |

## Editor

In the agent and terminal panes the editor is `cs-edit`: it opens the file in
a new tab of the session's nvim, focuses the nvim pane, and waits until the tab
is closed. Commands you run with the Bash tool have no terminal, so `cs-edit`
refuses and the command fails. Never leave an editor to open: use
`git commit -m`/`-F`, `GIT_EDITOR=true git rebase --continue`,
`GIT_SEQUENCE_EDITOR=…` for `rebase -i`, and so on.

Check if you're in a coding session:

```bash
echo "$CODING_SESSION_NVIM_SOCK"
```

If empty, there is no coding session active.

## Interacting with Panes

- **To send commands to nvim**: Use the `neovim-rpc` skill patterns with
  `$CODING_SESSION_NVIM_SOCK` as the server address.
- **To run commands in the terminal pane**: in kitty, use the `kitty-terminal`
  skill with `$CODING_SESSION_TERMINAL_KITTY_WINDOW_ID`; in Rex, the
  `rex-terminal` skill with `$CODING_SESSION_TERMINAL_REX_BLOCK`.

## File Requests

When the user asks to "open", "show me", or "view" a file, **open it in the
coding session's nvim** — do not display file contents in the chat. Use the
`neovim-rpc` skill to send the file to nvim via `--remote`.

## Opening a Prompt in nvim

To open a command prompt in the coding session's nvim (e.g., for the user to
type a command or search):

```bash
nvim --server "$CODING_SESSION_NVIM_SOCK" --remote-send ':<Space>'
```

To pre-fill a specific Ex command for the user to confirm:

```bash
nvim --server "$CODING_SESSION_NVIM_SOCK" --remote-send ':edit '
```

## Tab Title

The tab is titled "Coding Session: <dirname>" when the session is created.
While the agent runs, the Claude Code hook `~/.claude/hooks/code-session-state.py`
appends a state glyph: "Coding Session: <dirname> ⏳" (working), "✋" (needs
input) or "✓" (idle). Anything that finds a session by its title must match the
"Coding Session: " prefix, not the exact title. The same hook writes the state
to `~/.cache/code-session/state/<agent kitty window id>.json`, which the Alfred
`cs` filter and `csx` read.

In Rex the session is named for the repo, with a tab per checkout. The tab
starts as the worktree's slug (or the branch) and the agent renames it after its
task with `rex window rename <label>`; never rename the session. Rex tabs have
no "Coding Session: " prefix.

In Rex the hook writes `~/.cache/code-session/rex-state/<agent block uuid>.json`
instead, and reports the state to Rex with the Program Status Protocol
(OSC 7501): working, blocked (permission or question), done at the end of a
turn. Rex shows it on the tab and in its session picker, so the title glyph is
off there by default (`CODE_SESSION_TAB_GLYPH=1` turns it on).

## Multiple Sessions

Multiple coding sessions can run simultaneously in different kitty tabs or
Rex windows. In kitty each has unique IDs derived from the OS window and tab
IDs; in Rex, from the agent pane's block ID. nvim sockets and terminal targets
never collide.

## Rex: Sessions That Outlive the App

A Rex server keeps sessions running with no app attached, and restores them
(same block IDs) after it restarts. Claude Code resumes in place, and nvim
comes back with the same `--listen` socket (a resume rule in
`~/.config/rex/init.lua`). A resumed program gets a fresh environment, so
`code-session` also writes the session's variables to
`~/.cache/code-session/rex/<agent block uuid>.fish`, and
`~/.config/fish/conf.d/code-session-rex.fish` re-exports them in each pane.
