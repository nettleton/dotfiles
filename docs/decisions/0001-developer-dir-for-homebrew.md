# ADR-0001: Set DEVELOPER_DIR for Homebrew on org-managed Macs

## Status

Proposed — 2026-08-01

## Context

On org-managed work Macs, the system-installed Xcode.app (and the `xcode-select`
symlink pointing at it) is:

- Often significantly older than Homebrew's minimum-required version. Homebrew
  aborts with "Your Xcode is too outdated" before running any formula's install
  step, even for binary-only bottles that would never invoke a compiler.
- Not user-upgradable in place — Xcode.app is provisioned by IT.
- Repointable only via `sudo xcode-select -s …`, and sudo on these machines is
  MDM-gated with a short TTL: interactive reauth is required essentially every
  invocation, and unattended jobs can't sudo at all.

Newer Xcode bundles are, however, installable ad-hoc via Jamf Self-Service into
a versioned path (e.g. `/Applications/Xcode26.2.app`). These live entirely in
user space, don't participate in the system `xcode-select` symlink, and don't
require admin rights to install.

The immediate blocker: `run_onchange_after_01_install-brew-packages` fails on
these machines the moment Homebrew's Xcode gate trips. The bigger blocker is
`io.nettleton.brew-update` (see
`private_Library/LaunchAgents/io.nettleton.brew-update.plist.tmpl`), the daily
gated updater — it's fully unattended, can't prompt for sudo, and needs a
solution that works from a LaunchAgent context with no login shell involved.

`DEVELOPER_DIR` is the natural lever. It's a first-class Apple env var that
`xcode-select -p`, `xcrun`, and Homebrew all honor, it overrides the system
symlink per-process, and no admin rights are needed to set it.

## Decision

Set `DEVELOPER_DIR` to a Jamf-provisioned Xcode bundle on work machines, in
both entry points that touch Homebrew:

1. **Interactive shells** — export from `dot_config/fish/config.fish.tmpl`,
   gated on `.is_work_machine`, so ad-hoc `brew …` invocations Just Work in a
   terminal without ceremony. Emit nothing on personal Macs; leaving
   `DEVELOPER_DIR` unset lets Homebrew fall through to the system `xcode-select`
   path, unchanged from today's behavior.
2. **The `io.nettleton.brew-update` LaunchAgent** — add `DEVELOPER_DIR` to the
   plist's `EnvironmentVariables` dict alongside the existing `PATH` entry.
   LaunchAgents inherit no login-shell environment, so the fish export in (1)
   is invisible to launchd; the plist has to carry it explicitly.

**Path resolution:** store the chosen bundle path as a chezmoi template
variable (e.g. `.work.xcode_developer_dir`) resolved from
`.chezmoi.toml.tmpl` — most likely by a Jamf-installed-Xcode glob at template
render time picking the newest `/Applications/Xcode*.app`. Baking the resolved
path into templates means the plist gets a literal string (launchd doesn't do
shell expansion) and both entry points agree by construction. On work machines
with no `Xcode*.app` present, template rendering should hard-fail — a work
machine without Homebrew usable is a broken state we want to surface loudly
at `chezmoi apply`, not paper over.

**Refresh path:** when Jamf drops a newer bundle (e.g. `Xcode27.0.app`) next
to the old one, the next `chezmoi apply` re-renders the plist with the newer
path, and `run_onchange_after_99-01_load-brew-update-agent` reloads the agent
automatically (it's `run_onchange`, so any plist content change triggers a
reload). No manual step.

## Alternatives Considered

- **`sudo xcode-select -s /Applications/Xcode26.2.app/Contents/Developer` at
  bootstrap.** Rejected: sudo is MDM-gated and short-TTL on work Macs,
  requiring reauth on every apply, and the LaunchAgent can't self-repair a
  wrong system selection at all. Also fights `xcode-select`'s "one true global
  selection" model — the moment IT re-runs a config profile, the symlink can
  flip back.
- **A `xcode-select` shim earlier on `PATH`.** Rejected: fragile (breaks any
  process that resolves `/usr/bin/xcode-select` by absolute path, e.g. through
  `xcrun`), and Homebrew's own version check doesn't actually route through
  `xcode-select` — it reads `DEVELOPER_DIR` / `xcrun -f` directly.
- **Ask IT to update system Xcode.** The reason this ADR exists.
- **Install CLT (`/Library/Developer/CommandLineTools`) instead of pointing at
  the Jamf Xcode.** CLT is enough for Homebrew and doesn't need admin, but on
  these machines the presence/version of CLT is also org-controlled, whereas a
  Jamf-Self-Service Xcode is a lever we can pull ourselves. If a machine ends
  up with fresh CLT and no Jamf Xcode, pointing `DEVELOPER_DIR` at
  `/Library/Developer/CommandLineTools` is a valid fallback in the resolution
  logic; this ADR doesn't preclude it.

## Consequences

- Adds one work-machine-only template variable and two consumers (fish config
  export, LaunchAgent plist env). Personal Macs stay on today's code path with
  zero change.
- Introduces a hard-fail dependency on Jamf-installed Xcode being present on
  work machines. That matches reality — `brew` doesn't work on these machines
  without it — so surfacing the failure at `chezmoi apply` time (rather than
  the first time the LaunchAgent runs at 10:00 tomorrow) is the right trade.
- The LaunchAgent plist gains a machine-specific literal path. Between
  Xcode upgrades this is stable; on upgrade, `run_onchange_after_99-01`
  handles the reload transparently because the plist content changes.
- Any future automation that shells out to Homebrew from launchd (not just
  `brew-update`) will need to set `DEVELOPER_DIR` the same way. Worth calling
  out in the plist as a comment so the pattern is discoverable.
