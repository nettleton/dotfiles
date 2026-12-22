# ADR-0002: Plumb an NVD API key into the daily brew updater

## Status

Accepted — 2026-09-19. Key obtained (NIST's form eventually accepted a
submission); plist template edited; awaiting `chezmoi apply`.

## Context

`io.nettleton.brew-update` runs `brew safe-upgrade` and `brew safe-install`
daily. Both gate every candidate through a CVE check against NIST NVD. NIST
throttles anonymous callers to **5 requests per rolling 30 seconds**; with an
API key that ceiling rises to **50 requests / 30 seconds**
(see `/opt/homebrew/opt/safe-upgrade/libexec/dependency_security_check.py:601-613`).

The 2026-09-15 run demonstrated the failure mode. After the first ~10 lookups
NVD returned HTTP 429 for the remainder of the batch, and safe-upgrade —
correctly fail-closed — marked ~90 packages `[skip]` and held them. `Results: 0
clean` even though the age gate had cleared many of them. The updater already
retries 3× with 6 s backoff (`NVD_MAX_RETRIES` / `NVD_RETRY_BASE_SECONDS`); the
cascade is what remains after retries exhaust. Nothing dangerous lands (that's
the point of fail-closed), but legitimate upgrades stall indefinitely on any
day the batch is big enough to trip the anonymous limit.

The env-var contract is documented in `dependency_security_check.py:619-635`:
`brew` re-execs external commands through `env -i` with a `HOMEBREW_*`
allowlist, so a plain `NVD_API_KEY` export is dropped before `brew
safe-upgrade` starts. `HOMEBREW_NVD_API_KEY` survives, and safe-upgrade accepts
either spelling when they reach it.

**Why this is not landing today.** NIST's request-a-key form
(<https://nvd.nist.gov/developers/request-an-api-key>) is currently returning
Cloudflare Turnstile error **110200 ("Domain not allowed")** in the browser
console. That's a sitekey/hostname misconfig on NIST's end — the Turnstile
widget on their page isn't in the allowlist for the sitekey it's using, so no
valid token can ever be produced and the form rejects every submission with
"form errors". Reproduced across regular Chrome, incognito Chrome, and Safari
from a residential connection with no VPN. Not fixable client-side.

## Decision

Once a key is obtained, plumb it into the daily job via the launchd plist's
existing `EnvironmentVariables` dict. No changes to `daily_update.sh`.

In `private_Library/LaunchAgents/io.nettleton.brew-update.plist.tmpl`:

```xml
<key>EnvironmentVariables</key>
<dict>
  <key>PATH</key>
  <string>/opt/homebrew/bin:/opt/homebrew/sbin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  <key>HOMEBREW_NVD_API_KEY</key>
  <string>{{ onepasswordRead "op://Private/NIST NVD API Key/credential" }}</string>
</dict>
```

- **`HOMEBREW_NVD_API_KEY`, not `NVD_API_KEY`.** Required so the value survives
  brew's env scrub when the plist's bash re-execs into `brew safe-upgrade`.
- **Resolved via `onepasswordRead` at `chezmoi apply` time**, matching the
  existing secrets pattern (`private_dot_netrc.tmpl:2`, the
  `private_dot_ssh/*.pub.tmpl` set). The 1Password prompt fires during apply,
  which is always interactive — so this does not violate the "no `op` calls in
  unattended jobs" rule that keeps `daily_update.sh` free of `op read` (see the
  comment at `tests/wrapper/daily_update.sh:85-91`).
- **Reload is automatic.** `run_onchange_after_99-01_load-brew-update-agent`
  re-loads the LaunchAgent whenever the rendered plist changes, so `chezmoi
  apply` is the only step needed.

## Rollout

1. ~~Request a key at <https://nvd.nist.gov/developers/request-an-api-key>~~
   Done 2026-09-19. NIST's Turnstile eventually issued a valid token; no
   contact-support escalation was needed.
2. ~~Store in 1Password at `op://Private/NIST NVD API Key/credential`.~~ Done.
3. ~~Wire `HOMEBREW_NVD_API_KEY` into the plist template's
   `EnvironmentVariables` dict via `onepasswordRead`.~~ Done.
4. `chezmoi apply` — re-renders the plist and
   `run_onchange_after_99-01_load-brew-update-agent` reloads the LaunchAgent
   because the plist content hash changed.
5. Confirm at the next 10:00 fire (or `launchctl kickstart -k
   gui/$UID/io.nettleton.brew-update` to trigger sooner): the `~/Library/Logs/io.nettleton.brew-update.log`
   should no longer emit `HTTP Error 429` `[skip]` lines during "Running
   security checks".

## Alternatives Considered

- **Do nothing; let the updater keep hitting the anonymous limit.** Rejected
  as the steady state, accepted as the interim until a key is obtainable.
  Fail-closed means it's safe — nothing bad installs — but the upgrade backlog
  grows silently and the log fills with alarming-looking `[skip]` lines that
  train the eye to ignore real failures.
- **Fetch the key via `op read` at run time inside `daily_update.sh`.**
  Rejected for the reason called out in the script's own comment: 1Password
  app integration turns any `op` call into a GUI auth prompt, and an
  unattended launchd job must never depend on one. Resolving through
  `onepasswordRead` at apply time sidesteps this entirely.
- **Bake the key literally into the plist template (no 1Password).** Rejected.
  The template is checked into git; even in a private repo, a credential in
  source is a credential leaked. The `onepasswordRead` route costs one line
  and keeps the key out of the tree.
- **Rate-limit the updater ourselves (sleep between packages, batch across
  days).** Rejected. Would require invasive changes to safe-upgrade (not our
  code), and even at the anonymous ceiling a run with many transitive deps
  can't fit inside 5 req / 30 s without spreading over hours — which conflicts
  with the "one bounded daily run" shape of the LaunchAgent.
- **Drop the CVE check entirely on the daily job (`--no-vuln-check` or
  similar).** Rejected. The whole point of the daily job going through
  `safe-upgrade` rather than `brew upgrade` is that gate; removing it defeats
  the reason the wrapper exists.

## Consequences

- One additional line in the plist template and one new 1Password item. No
  code changes to `daily_update.sh`.
- The rendered plist lands under `~/Library/LaunchAgents/` with default file
  perms (0644 today), under a `~/Library` directory that's already 0700 by
  macOS convention. Only `$USER` and root can read the file locally; that's
  the same exposure model already applied to `~/.netrc` after this repo's
  templates render, so no new threat surface.
- Runs that today complete with "0 clean" will start actually upgrading.
  Expect a burst of upgrades on the first successful run after the key lands,
  as the backlog of currently-held-but-clean packages clears.
- Any future automation that queries NVD from launchd should follow the same
  pattern: add `HOMEBREW_NVD_API_KEY` (from `onepasswordRead`) to the plist,
  not the script.
