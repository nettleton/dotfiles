#!/usr/bin/env python3
"""PreToolUse hook (Bash): Claude may read or type only into its own Rex panes.

Registered for every Claude Code session (.chezmoitemplates/claude/
code-session-hooks.json), not just while a skill is loaded, because any
session can reach the Rex server on this Mac.

The rex commands that read a pane's contents or send it input (capture,
send, send-key, block call, block stream, and their `rex block` forms; `rex
do` with a terminal block action such as com.superlogical.terminal.write)
are allowed only when every target, named explicitly with -b/--block, is
  - the coding session's terminal pane, $CODING_SESSION_TERMINAL_REX_BLOCK, or
  - a pane Claude made for itself: its Rex label starts with "claude-"
    (`rex split|run --label claude-<name>`), checked with `rex block inspect`.
Anything else is refused, including:
  - no -b (rex would fall back to $REX_BLOCK or the focused pane),
  - a -b value the hook can't resolve, such as "$server_block",
  - -s/--session or -w/--window (they pick a pane some other way),
  - -S/--server (another Mac's server),
  - Lua scripts (`rex do -e`, `rex do script.lua`, `rex do -`), which can
    reach any pane, and the raw API methods that do the same
    (`rex api call block.method|block.event|client.key|client.action|
    data.connect`).

The rex skill that `rex skill setup` installs has Claude make panes of its
own and work in them; with the label, that keeps working, while the user's
own panes stay out of reach.

Other rex commands (ls, inspect, split, ...) pass through to the normal
permission rules. This is a guard against mistakes, not a sandbox: it reads
the command line, so a rex call hidden in a script, `sh -c '...'` or an alias
isn't seen, and a label is only a convention.

It reads the command twice: as shlex's words, and as a crude scan of the raw
text for rex at the start of a command, because quotes shlex misreads
(apostrophes in prose) can fail the parse or merge `; rex capture ...` into
one word. Heredoc bodies are dropped first (they're data: a commit message
saying "1Password's" mustn't block), except when the heredoc feeds a shell or
ssh, whose body is checked as commands. Tests: tests/hooks/.

Exit 0 = allow, exit 2 = block (the reason on stderr goes back to Claude).
"""
import json
import os
import re
import shlex
import subprocess
import sys

VAR = "CODING_SESSION_TERMINAL_REX_BLOCK"
CONTENT = {"capture", "send", "send-key"}
BLOCK_CONTENT = {"capture", "send", "send-key", "call", "stream"}
# `rex do` actions that act on a terminal block (read it, type into it, ...).
TERMINAL_ACTION = "com.superlogical.terminal."
# Server API methods that reach into any block.
API_CONTENT = {"block.event", "block.method", "client.key", "client.action",
               "data.connect"}
OWN_LABEL = "claude-"
VALUE_OPTS = {"-b", "--block", "-s", "--session", "-w", "--window",
              "-S", "--server", "--format", "--action", "-C", "--client",
              "--args", "--origin", "--for", "-a", "--label", "--split",
              "--ratio", "-c", "--cwd", "--shell", "--env", "--timeout",
              "--color"}
SEPARATORS ={";", "&", "&&", "|", "||", "(", ")", "\n"}


def block(reason):
    sys.stderr.write("rex-session-guard: %s\n" % reason)
    sys.exit(2)


# A heredoc operator (not a <<< here-string) and its delimiter word.
HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([A-Za-z_][\w.-]*))")
# A shell that runs its stdin as commands: `bash <<EOF`, `ssh host <<EOF`.
SHELL_STDIN = re.compile(r"(?:^|[\s;&|(])(?:\S*/)?(?:ba|z|da|k|fi|c|tc)?sh(?:\s|$)|(?:^|[\s;&|(])ssh\s")


def heredocs(cmd):
    """(cmd without heredoc bodies, bodies whose reader runs them as commands).

    shlex knows nothing of heredocs, so a body's apostrophes ("1Password's")
    would open quotes that never close. A body is data, unless it feeds a shell.
    """
    out, run, pending = [], [], []
    lines = cmd.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            word = m.group(2) or m.group(3) or m.group(4)
            pending.append((word, bool(m.group(1)), bool(SHELL_STDIN.search(line[:m.start()]))))
        for word, dash, shell in pending:
            body = []
            while i < len(lines):
                end = lines[i].lstrip("\t") if dash else lines[i]
                i += 1
                if end == word:
                    break
                body.append(lines[i - 1])
            if shell:
                run.append("\n".join(body))
        pending = []
    return "\n".join(out), run


# A rex command in the raw text: at the start of a command (after a
# separator, `$(`, a backtick, or env assignments), so prose that mentions rex
# doesn't count. Runs to the next separator.
RAW_REX = re.compile(r"(?:^|[;&|(`\n])\s*(?:\w+=\S*\s+)*(?:(?:command|exec|env|nohup|time|sudo)\s+)*"
                     r"(?:\S*/)?rex(?=\s|$)([^;&|()`\n]*)")


def raw_rex_calls(cmd):
    """The argument words of each rex command in cmd, split crudely, as a check
    that doesn't depend on shlex: quotes it misreads can merge a whole
    `; rex capture ...` into one word it never looks at."""
    for m in RAW_REX.finditer(cmd):
        yield [w.strip("'\"") for w in m.group(1).split()]


def segments(cmd):
    # Backticks start a command too; splitting on them can only add checks.
    lex = shlex.shlex(cmd.replace("`", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    seg = []
    for tok in lex:
        if tok in SEPARATORS or set(tok) <= set(";&|()<>"):
            if seg:
                yield seg
            seg = []
        else:
            seg.append(tok)
    if seg:
        yield seg


def is_rex(tok):
    return os.path.basename(tok.strip("`\"'$(")) == "rex"


def option(arg, short, long):
    """Return (matched, inline value or None) for -x / -xVALUE / --long / --long=VALUE."""
    if arg == short or arg == long:
        return True, None
    if arg.startswith(long + "="):
        return True, arg[len(long) + 1:]
    if len(short) == 2 and arg.startswith(short) and not arg.startswith("--"):
        return True, arg[2:]
    return False, None


def resolve(target):
    """(block id, label) of a -b value, via `rex block inspect`, or None."""
    try:
        out = subprocess.run(
            ["rex", "block", "inspect", target, "--json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=3,
            env=dict(os.environ, REX_AUTOSTART="0"),
        )
        b = json.loads(out.stdout)["block"]
        return b.get("block_id") or "", b.get("label") or ""
    except Exception:
        return None


def check(args):
    """args: the words after `rex`. Returns a reason to block, or None."""
    # The non-option words (subcommand, positionals), skipping the values of
    # options that take one, so `rex -S host capture` still finds `capture`.
    words, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in VALUE_OPTS:
            skip = True
        elif not a.startswith("-"):
            words.append(a)
    if not words:
        return None
    if words[0] == "block":
        sub = words[1] if len(words) > 1 else ""
        if sub not in BLOCK_CONTENT:
            return None
        name = "rex block " + sub
    elif words[0] in CONTENT:
        sub = words[0]
        name = "rex " + sub
    elif words[0] == "do":
        sub = "do"
        act = words[1] if len(words) > 1 else ""
        if "-" in args or any(option(a, "-e", "--eval")[0] for a in args) \
                or "/" in act or act.endswith(".lua"):
            return ("rex do: Lua scripts can reach any pane, so they aren't "
                    "allowed; use rex capture/send -b on your own pane")
        if not act.startswith(TERMINAL_ACTION):
            return None
        name = "rex do " + act
    elif words[0] == "api" and len(words) > 2 and words[1] == "call":
        if words[2] in API_CONTENT:
            return ("rex api call %s can reach any pane; use rex capture/send/"
                    "block call -b on your own pane instead" % words[2])
        return None
    else:
        return None

    allowed = os.environ.get(VAR, "")
    ok = {allowed, "$" + VAR, "${%s}" % VAR} if allowed else set()
    how = ("-b with this session's terminal (\"$%s\") or a pane you made "
           "with --label %s<name> (target it by that label)" % (VAR, OWN_LABEL)
           if allowed else
           "-b with a pane you made with --label %s<name> (`rex split|run "
           "--label %s<name>`; target it by that label)" % (OWN_LABEL, OWN_LABEL))

    targets = []
    i = 0
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else None
        for short, long in (("-s", "--session"), ("-w", "--window"), ("-S", "--server")):
            if option(a, short, long)[0]:
                return "%s: %s isn't allowed; use %s" % (name, a.split("=")[0], how)
        hit, val = option(a, "-b", "--block")
        if hit:
            if val is None:
                if nxt is None:
                    return "%s: -b without a block" % name
                val = nxt
                i += 1
            targets.append(val)
        i += 1

    # `rex block stream BLOCK`: the block is positional.
    if sub == "stream" and words[0] == "block":
        pos = words[2:3]
        targets += pos

    if not targets:
        return "%s needs %s (without -b rex picks $REX_BLOCK or the focused pane)" % (name, how)
    for t in targets:
        if t in ok:
            continue
        if "$" in t or "`" in t:
            return "%s: can't check the target %s before it runs; use %s" % (name, t, how)
        r = resolve(t)
        if r is None:
            return "%s: no Rex block %s (rex block inspect failed)" % (name, t)
        block_id, label = r
        if (allowed and block_id == allowed) or label.startswith(OWN_LABEL):
            continue
        return "%s target %s isn't yours (label %r); use %s" % (name, t, label, how)
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if data.get("tool_name") != "Bash":
        return
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if "rex" not in cmd:
        return
    reason = guard(cmd)
    if reason:
        block(reason)


def guard(cmd, depth=0):
    """A reason to block cmd, or None."""
    if "rex" not in cmd:
        return None
    cmd, bodies = heredocs(cmd)
    for body in bodies:
        if depth < 3:
            reason = guard(body, depth + 1)
            if reason:
                return reason
    # Precise: shlex's words. It can fail on (or misread) quotes it doesn't
    # understand, so the crude raw scan below always runs as well.
    try:
        segs = list(segments(cmd))
    except ValueError:
        segs = []
    for seg in segs:
        for i, tok in enumerate(seg):
            if is_rex(tok):
                reason = check(seg[i + 1:])
                if reason:
                    return reason
                break
    for args in raw_rex_calls(cmd):
        reason = check(args)
        if reason:
            return reason
    return None


if __name__ == "__main__":
    main()
