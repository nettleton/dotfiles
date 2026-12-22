#!/usr/bin/env bash
# Claude Code hook tests: unittest suites in tests/hooks/, run against the
# source files in dot_claude/hooks/. Hermetic (stubs stand in for the CLIs).

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

section "Claude Code hooks"

for t in "$(dirname "${BASH_SOURCE[0]}")"/../hooks/test_*.py; do
  name=$(basename "$t" .py)
  if out=$(/usr/bin/python3 -I "$t" 2>&1); then
    pass "$name: $(printf '%s\n' "$out" | grep '^Ran ')"
  else
    printf '%s\n' "$out" | sed 's/^/    /'
    fail "$name failed"
  fi
done

# The settings.json merge must be idempotent: a hook whose command the OURS
# markers don't match would be appended again on every apply.
section "settings.json hook merge"
if have chezmoi; then
  workdir="$(mktemp -d -t chezmoi-hooks.XXXXXX)"
  trap 'rm -rf "$workdir"' EXIT
  for profile in personal work; do
    m="$workdir/$profile-modify"
    if ! chezmoi --config "$TESTS_DIR/fixtures/$profile.toml" --source "$REPO_ROOT" \
           --persistent-state "$workdir/$profile-state.db" --cache "$workdir/$profile-cache" \
           execute-template <"$REPO_ROOT/dot_claude/modify_private_settings.json.tmpl" >"$m" 2>/dev/null; then
      fail "$profile: modify_private_settings.json.tmpl doesn't render"; continue
    fi
    chmod +x "$m"
    echo '{}' | "$m" >"$workdir/$profile-1.json" && "$m" <"$workdir/$profile-1.json" >"$workdir/$profile-2.json" || {
      fail "$profile: the merge script failed"; continue; }
    if ! cmp -s "$workdir/$profile-1.json" "$workdir/$profile-2.json"; then
      fail "$profile: a second merge changes settings.json (a hook isn't matched by OURS)"
    elif dup=$(/usr/bin/python3 -I -c '
import json, sys
h = json.load(open(sys.argv[1])).get("hooks", {})
cmds = [(ev, x["command"]) for ev in h for g in h[ev] for x in g["hooks"]]
d = sorted({c for c in cmds if cmds.count(c) > 1})
print("; ".join(f"{e}: {c}" for e, c in d)); sys.exit(1 if d else 0)
' "$workdir/$profile-2.json"); then
      pass "$profile: merge is idempotent, no duplicate hooks"
    else
      fail "$profile: duplicate hooks: $dup"
    fi
  done
else
  warn "chezmoi not installed; skipping the settings.json merge check"
fi

summary_exit
