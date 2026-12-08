#!/usr/bin/env python3
"""Tests for dot_claude/hooks/executable_rex-session-guard.py.

Runs the hook as Claude Code does (PreToolUse JSON on stdin, exit 2 = block)
with a stub `rex` on PATH, so `rex block inspect` answers without a server:
a block labeled claude-* is Claude's own, anything else isn't.
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "..", "dot_claude", "hooks",
                    "executable_rex-session-guard.py")
TERMINAL = "block:01a2562b-6641-72ca-ac75-01635b9453ea"
STUB = """#!/bin/sh
# rex block inspect TARGET --json
case "$3" in
  claude-*) echo '{"block": {"block_id": "block:own", "label": "'"$3"'"}}' ;;
  block:*) echo '{"block": {"block_id": "'"$3"'", "label": "user-pane"}}' ;;
  *) exit 1 ;;
esac
"""


class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bin = tempfile.mkdtemp()
        rex = os.path.join(cls.bin, "rex")
        with open(rex, "w") as f:
            f.write(STUB)
        os.chmod(rex, os.stat(rex).st_mode | stat.S_IEXEC)

    def run_hook(self, command):
        env = dict(os.environ, PATH=self.bin + ":/usr/bin:/bin",
                   CODING_SESSION_TERMINAL_REX_BLOCK=TERMINAL)
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}}),
            capture_output=True, text=True, env=env)
        self.assertIn(p.returncode, (0, 2), p.stderr)
        return p.returncode, p.stderr

    def allowed(self, command):
        rc, err = self.run_hook(command)
        self.assertEqual(rc, 0, "blocked: %r\n%s" % (command, err))

    def blocked(self, command, why=""):
        rc, err = self.run_hook(command)
        self.assertEqual(rc, 2, "allowed: %r" % command)
        self.assertIn(why, err)

    # --- heredocs are data -------------------------------------------------

    def test_commit_heredoc_with_odd_apostrophes(self):
        # The original false block: shlex saw "1Password's" open a quote.
        self.allowed("git commit -F - <<'EOF'\nssh: lend 1Password's agent to the Mac\n"
                     "using a Rex session; rex-forward-agent follows the owner\nEOF\ngit log -1")

    def test_heredoc_mentioning_guarded_commands(self):
        self.allowed("cat > notes.txt <<EOF\nrex capture and rex send can't run here\nEOF")

    def test_dash_heredoc_with_tab_indented_end(self):
        self.allowed("cat <<-EOF\n\tdon't rex send\n\tEOF\necho ok")

    def test_two_heredocs_on_one_line(self):
        self.allowed("paste /dev/fd/3 3<<A <<B\nit's\nA\nrex send isn't run\nB")

    def test_here_string_is_not_a_heredoc(self):
        self.blocked("cat <<< hi; rex capture", "needs")

    def test_heredoc_fed_to_a_shell_is_checked(self):
        self.blocked("bash <<'EOF'\nrex capture -s other\nEOF", "-s isn't allowed")
        self.blocked("ssh host <<EOF\nrex send -b block:x hi\nEOF", "isn't yours")
        self.allowed('bash <<EOF\nrex capture -b "$CODING_SESSION_TERMINAL_REX_BLOCK"\nEOF')

    def test_commands_after_a_heredoc_are_checked(self):
        self.blocked("cat <<EOF\nit's fine\nEOF\nrex capture -s x", "-s isn't allowed")

    # --- quotes shlex misreads ---------------------------------------------

    def test_apostrophes_hiding_a_command(self):
        # shlex merges `t; rex capture -s x; echo won` into one word.
        self.blocked("echo don't; rex capture -s x; echo won't", "-s isn't allowed")

    def test_unbalanced_quote_with_no_rex_command(self):
        self.allowed("echo \"it's\" && grep -n rex-forward-agent CLAUDE.md && echo don't")

    def test_unbalanced_quote_still_checks_rex(self):
        self.blocked("echo it's; rex send hi", "needs")

    # --- the existing rules still hold -------------------------------------

    def test_own_terminal_by_variable(self):
        self.allowed('rex capture -b "$CODING_SESSION_TERMINAL_REX_BLOCK" | tail -5')
        self.allowed("rex block call -b $CODING_SESSION_TERMINAL_REX_BLOCK size")

    def test_own_terminal_by_id(self):
        self.allowed("rex send -b %s 'ls; pwd'" % TERMINAL)

    def test_claude_pane(self):
        self.allowed("rex send -b claude-build 'make test'")

    def test_someone_elses_pane(self):
        self.blocked("rex capture -b block:other", "isn't yours")

    def test_no_target(self):
        self.blocked("rex capture", "needs")

    def test_session_window_server(self):
        self.blocked("rex capture -s work", "-s isn't allowed")
        self.blocked("rex -S laptop send -b claude-x hi", "-S isn't allowed")

    def test_unresolvable_target(self):
        self.blocked('rex capture -b "$pane"', "can't check the target")

    def test_lua_and_raw_api(self):
        self.blocked("rex do -e 'print(1)'", "Lua")
        self.blocked("rex api call block.event '{}'", "can reach any pane")

    def test_harmless_rex_commands(self):
        self.allowed("rex ls --json | jq .")
        self.allowed("REX_AUTOSTART=0 rex forward ls")
        self.allowed("rex whoami; rex client ls --json")

    def test_env_prefix_and_substitution(self):
        self.blocked("REX_AUTOSTART=0 rex capture -s x", "-s isn't allowed")
        self.blocked("x=$(rex capture -s x)", "-s isn't allowed")
        self.blocked("echo `rex capture -s x`", "-s isn't allowed")

    def test_prose_mentioning_rex(self):
        self.allowed('git commit -m "make rex send work over ssh"')
        self.allowed("grep -n 'rex capture' CLAUDE.md")


if __name__ == "__main__":
    unittest.main()
