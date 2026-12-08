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

summary_exit
