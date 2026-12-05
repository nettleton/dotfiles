#!/usr/bin/env python3
"""PreToolUse hook (Bash): Claude may read or type into one Rex terminal only.

Registered for every Claude Code session (.chezmoitemplates/claude/
code-session-hooks.json), not just while a skill is loaded, because any
session can reach the Rex server on this Mac.

The rex commands that read a pane's contents or send it input (capture,
send, send-key, block call, block stream, and their `rex block` forms) are
allowed only when every target is the coding session's terminal pane,
$CODING_SESSION_TERMINAL_REX_BLOCK, named explicitly with -b/--block.
Anything else is refused, including:
  - no -b (rex would fall back to $REX_BLOCK or the focused pane),
  - -s/--session or -w/--window (they pick a pane some other way),
  - -S/--server (another Mac's server),
  - any rex content command outside a Rex coding session.

Other rex commands (ls, inspect, ...) pass through to the normal permission
rules. This is a guard against mistakes, not a sandbox: it reads the command
line, so a rex call hidden in a script, `sh -c '...'` or an alias isn't seen.

Exit 0 = allow, exit 2 = block (the reason on stderr goes back to Claude).
"""
import json
import os
import shlex
import sys

VAR = "CODING_SESSION_TERMINAL_REX_BLOCK"
CONTENT = {"capture", "send", "send-key"}
BLOCK_CONTENT = {"capture", "send", "send-key", "call", "stream"}
VALUE_OPTS = {"-b", "--block", "-s", "--session", "-w", "--window",
              "-S", "--server", "--format", "--action", "-C", "--client"}
SEPARATORS ={";", "&", "&&", "|", "||", "(", ")", "\n"}


def block(reason):
    sys.stderr.write("rex-session-guard: %s\n" % reason)
    sys.exit(2)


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
    else:
        return None

    allowed = os.environ.get(VAR, "")
    if not allowed:
        return "%s is only allowed in a Rex coding session (no $%s)" % (name, VAR)
    ok = {allowed, "$" + VAR, "${%s}" % VAR}

    targets = []
    i = 0
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else None
        for short, long in (("-s", "--session"), ("-w", "--window"), ("-S", "--server")):
            if option(a, short, long)[0]:
                return "%s: %s isn't allowed; target the session terminal with -b \"$%s\"" % (name, a.split("=")[0], VAR)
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
        return "%s needs -b \"$%s\" (without it rex picks $REX_BLOCK or the focused pane)" % (name, VAR)
    for t in targets:
        if t not in ok:
            return "%s target %s isn't this session's terminal (%s)" % (name, t, allowed)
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
    try:
        segs = list(segments(cmd))
    except ValueError:
        block("can't parse a command that mentions rex; split it up or quote it plainly")
    for seg in segs:
        for i, tok in enumerate(seg):
            if is_rex(tok):
                reason = check(seg[i + 1:])
                if reason:
                    block(reason)
                break


if __name__ == "__main__":
    main()
