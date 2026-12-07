#!/bin/sh
# SessionStart hook (code-session-hooks.json): in a code-session agent pane
# under Rex, ask Claude to name its tab (Rex window) after its task.
#
# code-session names the Rex session for the repo, with a tab per checkout,
# so 02-12 turns Rex's own naming off (`rex skill setup --session-naming=false`):
# it would rename the session all of the repo's worktrees share. This asks
# for the tab instead. SessionStart stdout becomes Claude's context.
[ -n "$REX_BLOCK" ] && [ "$CODING_SESSION_ROLE" = agent ] || exit 0
cat <<'EOF'
This pane is a code-session tab in Rex. The Rex session is named for the repo and holds one tab per checkout, so never rename the session.

Name this tab after the work as part of handling the first request that identifies it. Run `rex window rename <label>` (it renames the tab holding your pane) without waiting for the user to ask. Use two to four lowercase words joined by hyphens, such as `fix-login-redirect`. Name the task. Keep the existing label if it already describes the same work; a bare branch name such as `main` doesn't.
EOF
