# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

A [chezmoi](https://www.chezmoi.io/) dotfiles repository for macOS. Chezmoi manages dotfiles across multiple machines by maintaining source templates here (`~/.local/share/chezmoi/`) and applying them to the home directory.

## Key Commands

```bash
chezmoi apply                  # Apply all changes to home directory
chezmoi apply --dry-run        # Preview what would change
chezmoi diff                   # Show diff between source and destination
chezmoi edit <file>            # Edit a managed file (opens source)
chezmoi add <file>             # Add a new file to chezmoi management
chezmoi execute-template < file.tmpl  # Test template rendering
```

## Chezmoi Naming Conventions

Files use chezmoi's naming scheme to control behavior:
- `dot_` prefix → `.` in target (e.g., `dot_gitconfig.tmpl` → `~/.gitconfig`)
- `private_` prefix → file gets restrictive permissions
- `.tmpl` suffix → file is a Go template, rendered with data from `.chezmoi.toml.tmpl`
- `run_once_` prefix → scripts that run once per content change
- `run_onchange_` prefix → scripts that re-run whenever their rendered content changes (for package lists)
- `after_` attribute (`run_once_after_`, `run_onchange_after_`, `run_after_`) → script runs after ALL files/externals are applied
- Scripts are ordered alphabetically within their phase; numeric prefixes control execution order

## Important Constraints

- **Cannot call `chezmoi` from within a chezmoi script** — chezmoi holds a lock during apply, so `chezmoi source-path` etc. will timeout. Use hardcoded paths like `$HOME/.local/share/chezmoi`.
- **Template whitespace**: `{{-` and `-}}` trim whitespace. Both are needed on guards before shebangs (e.g., `{{- if ... -}}`) to avoid blank lines before `#!/bin/bash`.
- **Script/file ordering**: chezmoi orders update-phase entries by target path, and scripts in `.chezmoiscripts/` keep the `.chezmoiscripts/` prefix in that sort — which sorts BEFORE every home dotfile (`.config/…`, `.gitconfig`, …). A plain `run_once_`/`run_onchange_` script in `.chezmoiscripts` therefore never sees same-apply dotfile updates, and if it fails it aborts the apply before any dotfile lands. For this reason every non-bootstrap script here uses the `after_` attribute (files and externals are guaranteed to be applied first); only true bootstrap uses `run_before_`. Never add a plain (no-attribute) script to `.chezmoiscripts`.
- **`brew bundle`** does not support `--no-lock`.

## Architecture

### Configuration Data (`.chezmoi.toml.tmpl`)
All template variables are defined here. Only 2 interactive prompts (company, targetname) with smart defaults. Key data sections:
- `.targetname` — identifies which machine (e.g., "starship", "nessie", or work hostnames)
- `.is_work_machine`, `.is_personal_machine`, `.is_wife_machine`, `.is_child_machine`, `.is_laptop` — semantic boolean flags derived automatically
- `.personalpackages` — boolean toggling personal vs work-only package sets (derived from `not .is_work_machine`)
- `.work.*` — work domain, username, hostnames (derived from 1Password)
- `.op.*` — 1Password item references for secrets (SSH keys, tokens)

### Package Data (`.chezmoidata/packages.yaml`)
Declarative package lists for brew (taps, brews, casks, personal variants), fisher, go, Mac App Store apps, MailMate bundles (git repos), and NotePlan plugin repos (`noteplan:`). Referenced in templates as `.packages.*`. Editing this file triggers `run_onchange_` scripts to re-run.

### Tool Versions (`dot_config/mise/config.toml.tmpl`)
Python, Node, and their global packages (npm, pip) are managed by mise. This replaces pyenv and brew-installed node.

Note: `nettleton/tap` is a private repo fetched over HTTPS via the gh credential helper (`[credential "https://github.com"]` in dot_gitconfig) — deliberately not SSH, which would route `brew update` through the 1Password agent and prompt during unattended runs. `run_once_after_00-05` converts pre-existing SSH clones.

### External Downloads (`.chezmoiexternal.toml`)
Manages `fisher.fish` with weekly refresh via chezmoi's native external file support.

### Scripts (`.chezmoiscripts/`)
Two phases. `run_before_` scripts run before anything is applied (bootstrap only). Everything else carries the `after_` attribute (`run_once_after_` / `run_onchange_after_`) and runs after all files and externals are applied, so scripts always see current dotfiles. Within the after phase, scripts order alphabetically by their numeric prefix; `run_once_after_` and `run_onchange_after_` interleave.

**Bootstrap** (`run_before_`)
- `00` — Install Homebrew, 1Password, 1Password CLI, safe-upgrade if missing; prompt for sign-in
- `01` — Preflight checks

**`00-*` System config** (`run_once_after_`)
- `00-00` — Convert git origin to SSH
- `00-01` — Configure sudo Touch ID
- `00-02` — Configure remote access: sshd + Screen Sharing (non-work machines only)
- `00-03` — 1Password shell plugins (op plugin init brew)
- `00-04` — Install repo git hooks
- `00-05` — Convert nettleton/tap clone from SSH to HTTPS

**`01` Install brew packages** (`run_onchange_after_`)
- Fails fast (before installing or pruning anything) if the op token doesn't resolve or the private tap is unreachable; if the gh credential helper can't serve credentials yet (fresh machine), falls back to an inline token helper via `GIT_CONFIG_*` env vars scoped to the script
- Renders the Brewfile to a temp file (single source of truth: taps install and the prune both read it)
- Taps via a taps-only `brew bundle`; `trusted: true` on a tap entry emits the Brewfile `trusted:` keyword. Tap-trust state itself is declarative: `~/.homebrew/trust.json` is a chezmoi-managed template (`private_dot_homebrew/`) rendered from the same taps list, so ad-hoc trust drift is reverted on every apply
- Installs the MISSING (declared − installed) set via `brew safe-install --min-age 7` (age hold + CVE check + SHA verify; already-installed packages are never touched here — upgrades go through the daily gated `safe-upgrade`). After the held pass, anything still missing (held as too-new, or a live CVE) is offered for install with the freshness hold disabled (`--min-age 0`; CVE + SHA still enforced) via an interactive prompt — so a fresh machine is never left without a declared tool waiting on the age cushion. Non-interactive runs (no tty) skip the prompt and leave it held for the daily updater's reconcile pass. The age hold's job is to slow *upgrades*, not block *provisioning*.
- Prunes drift: `brew bundle cleanup --brews --casks` uninstalls any formula/cask not declared in the config (prints the plan, then `--force`). Scoped to brews+casks only — NOT taps/mas/go, which are separate managers absent from this Brewfile. Dependency closure of declared packages is preserved.
- Personal packages gated on `.personalpackages`
- On `.is_child_machine` (the only multi-user machine), `~/.homebrew/brew.env` (`private_dot_homebrew/brew.env.tmpl`) sets `HOMEBREW_CASK_OPTS=--fontdir=/Library/Fonts` so font casks install system-wide. brew reads it on every invocation (this script, interactive shells); `/Library/Fonts` is admin-group-writable, so no sudo. Fonts installed before the change stay in `~/Library/Fonts` until reinstalled
- On `.is_work_machine`, company policy restricts `/Applications`, so the same `HOMEBREW_CASK_OPTS` adds `--appdir=$HOME/Applications` (rendered as a literal path, since brew.env does no shell expansion): casks with a plain `.app` (Alfred, Rex, ...) install there without admin rights; `pkg`-installer casks ignore it. Scripts that look for an app bundle (02-12, 02-13, 04-03) check both `/Applications` and `~/Applications`. Apps already in `/Applications` stay there until removed and reinstalled
- Re-runs automatically when `packages.yaml` brew lists change
- Auth via 1Password shell plugin; the op-sourced GitHub token is exported as `GH_TOKEN` for safe-install's release-age checks
- `~/.homebrew/brew.env` also sets `HOMEBREW_NVD_API_KEY` (from 1Password at apply time) on every machine, so every safe-upgrade/safe-install run uses the 50 req/30s NVD rate limit instead of the anonymous 5 req/30s. It must be the `HOMEBREW_` spelling: brew drops non-`HOMEBREW_*` env vars before running external commands

**`02-*` Configure brew-installed packages** (`run_once_after_`)
- `02-00` — Fish shell (/etc/shells, chsh, fisher plugins, tide settings)
- `02-01` — Rust (rustup, CARGO_HOME)
- `02-02` — Go (GOPATH/GOBIN, /usr/local/netbin on work machines)
- `02-03` — mise install (Python, Node, Java, npm/pip packages; `run_onchange_after_`, re-runs when mise config changes)
- `02-04` — Containers (podman machine, podman-mac-helper, docker-compose symlink)
- `02-05` — SwiftBar defaults
- `02-06` — Git auth (gh/glab login + SSH key upload to GitHub/GitLab)
- `02-07` — TeamCity auth (work machines)
- `02-08` — Tailscale defaults
- `02-09` — calBuddy (account login, sync service; retries via exit 1 if calBuddy isn't installed yet)
- `02-10` — Vale sync
- `02-12` — Rex (`run_after_`, so it runs on every apply; personal/work Macs): links `~/.local/bin/rex` to `$HOMEBREW_PREFIX/bin/rex` (for ssh:// connections from other Macs), then `rex skill setup --agent claude` (Rex skill + the SessionStart hook Rex uses to resume Claude Code), then imports kitty's theme and applies the Rex.app settings listed in `.rex.settings` (`.chezmoidata/rex.yaml`), which `init.lua` can't hold yet (opens Rex in the background if needed). Rex.app refuses those settings until Remote Control is on (Rex > Settings > General, off by default; the script never turns it on). When everything is applied, the rendered script's hash goes in `~/.local/state/rex/dotfiles-configured`, and while it matches the script exits silently; anything unfinished (CLI held by the age gate, app not connected, Remote Control off, a setting failing) leaves the hash alone, so the next apply retries. Editing the script, `.rex.settings` or kitty's theme changes the hash. See **Rex** below
- `02-13` — Reload Rex config (`run_onchange_after_`; personal/work Macs): runs `rex config reload` whenever the rendered `init.lua` changes (its hash is in the script via `includeTemplate`). The Rex server (Rex Server.app) outlives Rex.app, so quitting the app doesn't pick up a new `init.lua`. No server running is fine (the next one loads the file); a failed reload prints Rex's error but doesn't stop the apply

**`03-*` Install packages via other managers** (`run_onchange_after_`)
- `03-02` — Go binaries from `.packages.go`
- `03-03` — Internal packages (work machines)

**`04-*` Install & configure apps** (mixed)
- `04-00` — Configure MailMate (`run_once_after_`; installed via `mailmate@beta` cask)
- `04-01` — Install Mac App Store apps (`run_onchange_after_`, from `.packages.mas.*`)
- `04-02` — Install MailMate bundles (`run_onchange_after_`, from `.packages.mailmate`). Clones each git repo (over SSH via the 1Password agent) to `~/.local/share/mailmate/bundles/<name>`, then symlinks every `*.mmbundle` found inside (root or nested; case-insensitive) into `~/Library/Application Support/MailMate/Bundles/` — the supported user extension point, which then holds only symlinks. Prunes our own stale/dangling symlinks; leaves unmanaged bundles, foreign symlinks, and dropped clones alone. Finally deletes `~/Library/Caches/com.freron.MailMate/BundlesIndex.binary`: MailMate caches its bundle scan there and doesn't notice new symlinks, so without this, linked bundles stay invisible across restarts. SSH (not HTTPS like the brew path) is fine here because this only runs during an interactive apply or a manual `git pull`, never the unattended daily updater. Repos remain real working copies: `cd` in and `git pull` to update manually.
- `04-03` — Install Alfred workflows (`run_after_`, so it runs on every apply; from `.packages.alfred`, plus `.packages.alfred_work` on work machines; not on the wife/child machines; skipped if Alfred or its prefs `workflows/` folder is missing). One repo per workflow, `info.plist` at the root. Development happens in other checkouts, so the script can only see a push by fetching: each apply fetches every clone in parallel over HTTPS through the gh credential helper (no 1Password prompt; clones made over SSH are switched to HTTPS), then fast-forwards it. Work repos spell the domain and username as the placeholders `WORK_DOMAIN` and `WORK_USER` (`insidelabs-git.WORK_DOMAIN/WORK_USER/name`; `packages.yaml` isn't a template and must never name either, and preflight's leak scan fails the apply if it does), which the template replaces with `.work.domain` and `.work.user`. They fetch over SSH through the 1Password agent, because dot_gitconfig rewrites their HTTPS URLs; SSH has a 10s connect timeout so being off VPN doesn't hang the apply. If a fetch fails (offline, say), it warns and uses the clone as it is. It prints nothing when no workflow changed. Clones live in `~/.local/share/alfred/workflows/<repo>`, which is a deploy mirror, not a dev checkout. The script copies (not symlinks) HEAD's committed files into `<Alfred prefs>/workflows/<repo minus "alfred-">`. The prefs path is the `current` key of `~/Library/Application Support/Alfred/prefs.json`; it syncs through iCloud, so one deployed copy reaches every Mac. Before writing, it hashes the live folder as a git tree, ignoring `prefs.plist` and `.DS_Store` via the clone's `.git/info/exclude`. If the tree equals HEAD, nothing happens. If it equals an older commit in HEAD's history, only the files that changed are deployed and the ones HEAD dropped are deleted. Anything else (edited in Alfred, or another branch) is left alone, and the script prints an `rsync` command that copies the edits back into the clone. Alfred rewrites `info.plist` in another order when a workflow's settings change in Alfred (Configure Workflow); a folder whose only difference from a commit in HEAD's history is such an `info.plist` (same content once workflow objects are sorted by uid, compared with `/usr/bin/python3`'s plistlib) counts as that commit: its `info.plist` is put back, then the update runs. `prefs.plist` holds User Configuration values, such as secrets, and is never committed or deleted. Alfred doesn't notice workflow folders added, removed or renamed outside Alfred Preferences (it errors with "working directory doesn't exist"), and such changes also arrive through iCloud, so on every Mac the script compares a fingerprint (folder names plus each managed `info.plist` hash) with `~/.local/state/alfred/workflows.fingerprint` and restarts Alfred when it changed. The first run on a Mac restarts Alfred once.
- `04-04` — Install NotePlan plugins and templates (`run_after_`, so it runs on every apply; from `.packages.noteplan`; not on the wife/child machines; silent if NotePlan is missing). Fetches and fast-forwards the clones in `~/.local/share/noteplan/plugins/<name>` the same way as 04-03 (parallel HTTPS through the gh credential helper; SSH clones are switched; a failed fetch warns and uses the clone as it is). The clones are deploy mirrors, not dev checkouts. The helper starts NotePlan's MCP server, so `~/.local/bin/noteplan-plugins install` runs only when a clone's HEAD differs from the last cleanly installed one, recorded in `<clone>/.git/noteplan-installed`. Exit 1 (something left alone) and errors aren't recorded, so the next apply retries; exit 3 (NotePlan unusable) stops the loop. It prints nothing when no HEAD moved. The helper writes HEAD's committed plugin folders (`<folder>/plugin.json`, ...) and `templates/*.md` (as `@Templates/` notes) through NotePlan's own MCP server (`NotePlan mcp-server`, 3.22+): NotePlan is sandboxed, so its Plugins folder needs Full Disk Access and doesn't follow symlinks. It only overwrites copies it finds in the clone's history; anything edited in NotePlan is left alone, with instructions to `pull` the edits into the clone. `noteplan-plugins status|diff|push|pull` are the dev commands; run them in a dev checkout.

**`05-*` macOS system configuration** (`run_once_after_`)
- `05-00` — Setup other users
- `05-01` — macOS UI/UX and input (computer name, dark mode, trackpad, keyboard, locale)
- `05-02` — Energy saving (pmset, hibernation guarded by `is_laptop`)
- `05-03` — Screen (screenshots, screensaver password)
- `05-04` — Finder (views, sidebar, Library visibility)
- `05-05` — Dock, Mission Control, hot corners (all disabled), dock item removal
- `05-06` — App defaults (Safari, Mail, Spotlight, Terminal/iTerm, Chrome, Activity Monitor, TextEdit, etc.)
- `05-07` — Conditional app restarts (Dock/Finder unconditional, others prompted)

**`99-*` End of apply**
- `run_onchange_after_99-01_load-brew-update-agent` — bootstraps/reloads the
  `io.nettleton.brew-update` LaunchAgent (daily gated brew updater, 10:00,
  `daily_update.sh --upgrade-capped`) whenever its chezmoi-managed plist changes
- `run_onchange_after_99-02_load-rex-forward-agent` — bootstraps/reloads the
  `io.nettleton.rex-forward-agent` LaunchAgent (`rex-forward-agent --local`,
  see **1Password prompts where you are**) whenever its plist or the script
  changes; personal/work Macs
- `run_onchange_after_99-03_load-courier-sync-agent` — bootstraps/reloads the
  `io.nettleton.courier-sync` LaunchAgent (`courier sync` every 15 minutes,
  log `~/.local/state/courier/sync.log`) whenever its plist changes; work
  Macs and the personal Mac (see **courier**)

### Rex (`dot_config/rex/`, beside kitty)
[Rex](https://www.superlogical.com/rex/docs/what-is-rex) is a terminal plus multiplexer whose server outlives the app, so sessions can be picked up from another Mac (ssh:// or Tailscale) or from Rex for iOS. It runs beside kitty for now; nothing kitty-specific was removed.
- **Installed by the `rex-app` cask** (in `casks`, so every Mac gets the app; its config and scripts are personal/work only). The cask links the CLI to `$HOMEBREW_PREFIX/bin/rex` and generates fish completions. Rex.app updates itself (`auto_updates`), so upgrades bypass the safe-upgrade age/CVE gate; only the first install goes through safe-install. `brew uninstall --zap` trashes `~/.config/rex`, which chezmoi rewrites on the next apply.
- **App settings (`.rex.settings` in `.chezmoidata/rex.yaml`)**: Rex's `rex.set` only covers resume rules so far, so Rex.app's settings (theme, font, toolbar layout, notifications) are a list of its `client.setting.*` actions, which 02-12 sends (`rex -C <client> actions --json` lists them and their choices). Add a setting there, not in Rex's Settings, or the next re-run reverts it. The dark theme is currently Rex's built-in Midnight Tundra; `dot_config/rex/themes/kitty-current.ghostty.tmpl` still converts kitty's `private_current-theme.conf` (Dimmed Monokai) to a Ghostty theme, which 02-12 imports (`client.theme.import`) so it stays one setting away. The font is Menlo, at kitty's size.
- **`dot_config/rex/init.lua.tmpl`**: kitty's custom key maps (tabs on cmd+left/right, scrolling, prompt jumps, split/close, and cmd+r for an exclusive resize mode: arrows 5%, shift+arrows 15%, `=` balances, Enter/Escape leaves; Rex's Refresh Sessions moves from cmd+r to shift+cmd+r), resume rules (nvim with its `--listen` socket; on work machines `devai launch claude`, which Rex can't resume through its built-in `claude` rule because Claude Code runs under devai) and `rex.host` entries for the work Macs. Rex runs the system ssh, so `~/.ssh/config` applies; on the personal machine the work Studio gets a `ProxyJump` through the work laptop (what `wm` does by hand). Tailscale serving is a Rex.app setting, not config.
- **`code-session`/`csx` support both terminals**: `__cs_term` picks the backend from `REX_BLOCK` (wins) or `KITTY_WINDOW_ID`. Under Rex the panes are built with `rex split`, wired by block ID, and the session's variables are also saved to `~/.cache/code-session/rex/<agent uuid>.fish` so `conf.d/code-session-rex.fish` can restore them after a Rex server restart. `csx` finds the agent through its tty (`ps -t`). The nvim pane starts nvim after `status job-control full`: without it, a `fish -C` command shares fish's process group, so Rex sees fish as the foreground program and its nvim resume rule never fires.
- **The session's nvim is the editor**: in a coding session's agent and terminal panes (kitty or Rex), `EDITOR`, `VISUAL` and `GIT_EDITOR` are `~/.local/bin/cs-edit` (`GIT_EDITOR` because `core.editor = nvim` would win over the others). code-session sets them in the agent pane; `config.fish` sets them in any pane that has `CODING_SESSION_NVIM_SOCK` and isn't the nvim pane, which also covers panes after a Rex restart. cs-edit opens the files in a new tab of the session's nvim (`nvim/lua/cs_edit.lua`), focuses the nvim pane, waits until no window shows them (`:wq`, `:q`, closing the tab), then focuses back. Without a tty (Claude's own Bash commands) it fails at once, so git aborts instead of waiting on a tab nobody sees. It runs plain `nvim` in the pane when the socket doesn't answer or it's given options (`+N`, `-R`).
- **Rex sessions per repo**: under Rex, `cs` keeps one session per repo, labeled with the repo's name (the main checkout's basename, so worktrees share it), with a tab per checkout. It builds in the current tab when that tab is in the repo's session, or is a session of its own and the repo has none yet (the session is renamed); otherwise it opens a tab in the repo's session (creating it if needed) and goes there (`rex window focus` plus `session.select` to this Mac's Rex.app, best effort, in the background). In a main checkout that already has a session (found through the `~/.cache/code-session/rex` registry, live while its agent pane exists in any Rex session) or managed worktrees, `cs` first fetches origin and offers the worktrees, the branches with no checkout (local, then origin's), a new branch, going to the open session, or a plain session here. `cs -w <name>` takes a branch (local or origin's, which gets a tracking branch) or part of one (it lists the matches), else makes a new branch named its slug. Opening a worktree's session goes to it if it's already open, builds in the current tab if that's a plain one-pane shell, and only otherwise opens a tab; `--continue` is added only when Claude Code has a transcript for the dir in `~/.claude/projects`. A tab starts as the worktree's slug (or the main checkout's branch); Claude then renames it after its task (`rex window rename`), asked to by `dot_claude/hooks/code-session-tab-name.sh`, a SessionStart hook that speaks only in a Rex agent pane. 02-12 runs `rex skill setup --session-naming=false` so Rex's own hook doesn't have Claude rename the shared session instead. kitty tabs keep "Coding Session: <dir>".
- **nvim comes back with its files**: `dot_config/nvim/lua/rex_session.lua` follows Rex's Neovim-sessions example: on every `SessionWritePost` it reports `nvim -S <file>` (OSC 7577, with `--listen <socket>` in a code-session pane), and `resume.trust.nvim-session` trusts only files under `~/.local/state/nvim/sessions`. A code-session nvim pane saves `code-session-<agent uuid>.vim` there shortly after its buffers or windows change (Rex gives no warning before it stops nvim); csx deletes it, and builds prune ones older than 30 days. The older `nvim --listen` detect rule stays as the fallback before the first save (a report always wins over detection).
- **Program Status (OSC 7501)**: `code-session-state.py` reports Claude Code's state to Rex (working / blocked / done); `daily_update.sh` reports its steps when run in a Rex terminal. Status shows on Rex's tabs only: 02-12 turns off every macOS notification, sound and the Dock badge, including notifications programs send themselves. Rex has no push to iOS yet.
- **Claude sees only its own terminal**: `dot_claude/hooks/rex-session-guard.py`, a PreToolUse hook in every Claude Code session (`code-session-hooks.json`), refuses the rex commands that read or type into a pane (`capture`, `send`, `send-key`, `block call`, `block stream`, `rex do com.superlogical.terminal.*`) unless every `-b` target is `$CODING_SESSION_TERMINAL_REX_BLOCK` or a pane whose Rex label starts with `claude-` (checked with `rex block inspect`), so the official `rex` skill can still drive panes Claude creates with `rex split|run --label claude-<name>`. No `-s`/`-w`/`-S`, no Lua (`rex do -e`/script), no `rex api call block.method|block.event|client.key|client.action|data.connect`. It parses the command line (shlex plus a raw scan for `rex` at the start of a command; heredoc bodies are skipped unless they feed a shell or ssh; tests in `tests/hooks/`, run by `tests/run.sh hooks`), so it guards against mistakes, not a determined script.
- **`modify_private_settings.json`** keeps hook groups that run a `rex` binary (Rex's own SessionStart hook), including on personal machines where the file is otherwise replaced.
- **iOS**: Rex for iOS has its own SSH key. Save its public key in 1Password as "Rex iOS SSH key", then turn on `.rex.ios_ssh_key.{personal,work}` in `.chezmoidata/rex.yaml` to add it to `authorized_keys`.
- Rex can't resume, notify or run its CLI without a server; every script here sets `REX_AUTOSTART=0` so it never starts a second server beside Rex.app's.

### Conditional Targeting
Templates use semantic boolean flags (`.is_work_machine`, `.is_personal_machine`, etc.) to conditionally include config per machine. The `.chezmoiignore` file also conditionally excludes files based on these flags.

### Secrets Management
All secrets are fetched from 1Password via `op read` or chezmoi's `onepasswordRead` template function. SSH public keys are stored as `.tmpl` files that resolve 1Password references at apply time. Homebrew auth uses the 1Password shell plugin (sourced in fish config).

### SSH Configuration (`private_dot_ssh/`)
SSH config and keys are templated per-machine. The 1Password SSH agent is used for all hosts (`IdentityAgent` points to the 1Password agent socket). Config uses `{{ define "1password" }}` template to deduplicate agent settings.

**1Password prompts where you are.** Over ssh or in a Rex terminal served by another Mac, 1Password's approval dialog would appear on a screen nobody is at. So when a terminal's agent has keys (`ssh-add -l` succeeds), it was lent from the Mac you're at, and everything uses it instead of this Mac's 1Password. The check runs at use time, since a Rex shell outlives a forward:
- ssh: `Match exec "ssh-add -l ..."` → `IdentityAgent SSH_AUTH_SOCK`, ahead of every host block (the first value obtained wins)
- Commit signing: `gpg.ssh.program` is `~/.local/bin/git-ssh-sign` (in each `*_config/dot_gitconfig.tmpl`), which signs with `ssh-keygen` through a lent agent and otherwise runs `op-ssh-sign`
- op CLI: `conf.d/1password-lent-agent.fish` sets `OP_BIOMETRIC_UNLOCK_ENABLED=false` before each command while an agent is lent, so `eval (op signin)` asks for the password in the terminal

Lending is the `lend-agent` template (`ForwardAgent` plus a `LocalCommand`) on the hosts you connect to: the work laptop and Studio from the personal machine, and the work laptop and Studio from each other. `ForwardAgent` reaches only the ssh login shell. Rex terminals are children of the remote Rex server, so the `LocalCommand` runs `~/.local/bin/rex-forward-agent --background <rex.host label>` (zsh + jq).

**A session's agent follows the Mac using it.** A Rex session has one forwarded agent (the newest `rex forward ssh-agent` wins), and Rex gives all of a session's panes to the Rex.app last used on it (`block_owner_changed`, `reason: take`; `size_changed` events and `session.view` carry the owner too). `rex-forward-agent` follows that owner in two roles:
- **Lend** (`rex-forward-agent HOST`, one copy per host, started by the `LocalCommand`): follows HOST's events, and when this Mac's Rex.app (an `app` client with this Mac's label) takes a session, forwards this Mac's 1Password agent to it. A newer forward, or the host closing it, stops ours; the next take starts it again. When HOST's event stream ends it reconnects if HOST still answers (the connection behind it can drop while Rex.app's own reconnects, and that reconnect's `LocalCommand` found this copy still running), and stops when HOST doesn't (log: `~/.local/state/rex-forward-agent/<label>.log`).
- **Reclaim** (`rex-forward-agent --local`, the `io.nettleton.rex-forward-agent` LaunchAgent, loaded by 99-02 on personal/work Macs): follows this Mac's own server, and when this Mac's Rex.app takes a session (its peer pid is Rex.app; another Mac's Rex.app comes in through `sshd-session`), closes the ssh-agent forwards in it, so its terminals go back to this Mac's 1Password. This is what makes a one-way connection work: the laptop lends to a Studio session, you go back to the Studio, and only the Studio knows. Reconnects every 10s while no server is running (log: `~/.local/state/rex-forward-agent/local.log`).

Switching takes about a second after the take, and a Rex iOS client taking a session changes nothing (the last Mac to hold it keeps the agent). The lend role does nothing when started from an ssh login or a Rex terminal (`SSH_CONNECTION`/`REX_BLOCK`), so `wm`'s second hop doesn't lend the laptop's 1Password. The same template shares one connection per host (`ControlMaster auto`, `ControlPersist 10m`, sockets `~/.ssh/cm-%C`), so the helper's own `rex -S` connection rides on the first and 1Password approves once; `ServerAlive` drops a shared connection within a minute when its host goes away. Rex's `client.setting.remote_hosts.ssh.agent` settings only choose the agent used to log in, and `rex.on` isn't available in `init.lua`, hence the ssh trigger (Rex.app's ssh does run `LocalCommand`).

### Inbox / outbox (`dot_claude/skills/inbox-outbox/`, `nettleton/tap/ledger`)
A per-repo workflow for agent work, on personal/work Macs. The spec and the `ledger` CLI live in the private repo github.com/nettleton/ledger (`workflow.md` there is the standalone, shareable spec; `ledger workflow` prints it); the skill tells Claude how to follow it.
- **Folders** (main checkout's root, shared by every worktree; gitignored globally): `inbox/` holds inputs (emails, transcripts, Confluence pages), never edited; `inbox/processed/` holds the ones worked through. `outbox/` holds drafts to send (email for now; front matter `status: draft|ready`), `outbox/sent/` and `outbox/failed/` the delivered ones. Generated work goes to the project's Hugo site or the outbox, nothing else.
- **Ledger**: `.ledger.jsonl` at the main checkout's root (gitignored) records `ingested`, `processed`, `generated`, `status`, `delivered` and `failed` events, each with the agent session (`CLAUDE_CODE_SESSION_ID`). Inputs are `sha256:` of the inbox file, so lineage survives moves; outputs are `site:<page>[#ai-<id>]` or `outbox:<id>`. Lineage never goes in site front matter (the theme publishes it).
- **`ledger`** (brew `nettleton/tap/ledger`, in `brews` so every Mac gets it; released from its repo on Linux runners like cfl): `new email`, `generated`, `ingest`, `process`, `ready`/`reopen`, `sent`/`failed`, `check`, `trace`, `workflow`. This repo builds nothing.
- **Hooks** (`code-session-hooks.json`, every Claude Code session, no-ops until `ledger` is installed; found on PATH or at `/opt/homebrew/bin`): PreToolUse blocks `ledger ready` (only a person approves) and edits to existing inbox files; PostToolUse runs `ledger check` on outbox files Claude writes and rejects `derived_from`/`agent` front matter in Hugo `content/` pages.
- Action items in site pages carry IDs (`(owner: X, due: D, id: a1)`, anchor `#ai-a1`), supported by the per-project Hugo theme.
- Not yet: delivery (MailMate drafts, Message-IDs); `ledger sent` is recorded by hand.

### courier (`dot_config/courier/`, `nettleton/tap/courier`)
[courier](https://github.com/nettleton/courier) writes Teams Facilitator Loop notes as Markdown to project inboxes. The brew is on every Mac; the config and the sync agent are on the work Macs and the personal Mac (`is_work_machine` or `is_personal_machine`, via `.chezmoiignore`). Several Macs syncing is safe: courier writes a NotePlan section only when its text differs, and the section is the same on every Mac, so NotePlan sync never sees duplicates; inbox files go to each Mac's own sandboxes.
- **`modify_config.yaml`** is a modify template (`chezmoi:modify-template`, no `.tmpl` suffix, so `.chezmoi.stdin` is set). It writes the generic settings (`inbox_dir: inbox`, the repo's own `inbox/` rather than courier's `docs/inbox`; the `work` account; `noteplan:` pointed at the diary folder, so each note also lands in its NotePlan meeting note) down to a marker line and keeps everything below the marker from the current file. The routes (`projects:`, `ignore:`) go below it: they name meetings and repos, so they're never committed and each Mac keeps its own (NotePlan, above the marker, is the same everywhere). A file without the marker is kept, commented out, below it.
- **Sync**: the `io.nettleton.courier-sync` LaunchAgent (99-03) runs `courier sync` every 15 minutes. `courier login --account work` (device code) is a one-time manual step; until then each run logs that it isn't signed in. **Full Disk Access** is the other one, once per Mac: NotePlan's notes are in its app container, which macOS hides from the LaunchAgent. Add `~/.local/libexec/courier` with **+** in System Settings → Privacy & Security → Full Disk Access (⌘⇧G to type the path; it exists after the agent's first run). The Files & Folders "NotePlan" toggle won't turn on for courier's self-signed binary. chezmoi can't grant it (TCC needs MDM). The grant is by path, and brew's Cellar path changes on every upgrade, so the agent runs that fixed-path copy, refreshed from `/opt/homebrew/bin/courier` when it differs and then `exec`ed; the signing certificate is the same, so the grant holds across upgrades. Without it, courier 0.2.1+ logs a "can't read NotePlan folder" error each run; inbox notes still go out.

### Search (`dot_rgignore`)
`~/.rgignore` un-ignores `**/docs/emails/` (MailMate exports), `**/inbox/` and `**/outbox/` (each repo's root `inbox/` and `outbox/`, see **Inbox / outbox**, anchored as `/inbox/` and `/outbox/`), all ignored by `~/.gitignore_global`, for ripgrep, which reads it from every parent directory and ranks it above gitignore rules. Claude Code's Grep/Glob run ripgrep, so they see those files in any project under `~`; git and fd don't read it.

### Managed Configs (`dot_config/`)
Includes config for: fish shell, neovim (Lua-based with lazy.nvim), kitty, Rex, starship prompt, karabiner, gh/glab CLIs, SwiftBar plugins, fd, vale, zk, calBuddy, cfl (Confluence; config, with its token from 1Password, and the `confluence` skill on personal/work Macs only; the brew everywhere), and others.
