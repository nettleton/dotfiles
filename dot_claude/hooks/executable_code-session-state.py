#!/usr/bin/env python3
# Claude Code hook: record what this agent is doing so the Alfred `cs` script
# filter (Kitty workflow) can show every kitty coding session at a glance —
# working / needs input / idle, and for how long.
#
# One script handles every event (the event name comes in the stdin payload):
#   SessionStart      -> idle        (new / resumed / cleared session)
#   UserPromptSubmit  -> working     (records a truncated copy of the prompt)
#   PreToolUse        -> working     (records "last tool"); AskUserQuestion and
#                                    ExitPlanMode -> needs_input instead
#   PostToolUse       -> working     (a permission prompt was answered)
#   Notification      -> needs_input (permission / elicitation dialogs);
#                                    idle_prompt -> idle (also heals a turn
#                                    that was interrupted with Esc, which fires
#                                    no Stop hook)
#   Stop              -> idle        (notes background shells still running)
#   SessionEnd        -> state file removed, tab glyph cleared
#
# State lives in ~/.cache/code-session/state/<KITTY_WINDOW_ID>.json. The
# settings.json command guards on KITTY_WINDOW_ID so non-kitty sessions (the
# desktop app, IDEs) never even start python; this script re-checks anyway.
#
# Tab glyph: in a `cs` agent pane (CODING_SESSION_ROLE=agent) the tab title
# gets a trailing state glyph — "Coding Session: foo ⏳". The prefix is kept
# so csx and other title matchers still work. Set CODE_SESSION_TAB_GLYPH=0 to
# turn that off.
#
# Debugging: `touch ~/.cache/code-session/debug` appends every raw payload to
# ~/.cache/code-session/hook-debug.log; delete the file to stop.
#
# Must never print to stdout (UserPromptSubmit stdout becomes model context)
# and must never fail the hook: every error is swallowed, exit status is 0.

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

BASE_DIR = os.path.expanduser("~/.cache/code-session")
STATE_DIR = os.path.join(BASE_DIR, "state")
DEBUG_FLAG = os.path.join(BASE_DIR, "debug")
DEBUG_LOG = os.path.join(BASE_DIR, "hook-debug.log")

TITLE_PREFIX = "Coding Session:"
GLYPHS = {"working": "⏳", "needs_input": "✋", "idle": "✓"}
GLYPH_SUFFIX_RE = re.compile(r"\s+[⏳✋✓]\s*$")

# Tools whose PreToolUse means "Claude is now waiting on the user".
ASK_TOOLS = {
    "AskUserQuestion": "asks",
    "ExitPlanMode": "waiting for plan approval",
}
# Notification types that do not mean "needs input".
IGNORED_NOTIFICATIONS = {"auth_success"}

PROMPT_MAX = 240
STALE_SECONDS = 14 * 24 * 3600


def one_line(text, limit):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def load(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except Exception:
        return False


def prune():
    """Drop state files left behind by a kitty that is gone, or very old ones."""
    try:
        now = time.time()
        for name in os.listdir(STATE_DIR):
            if not name.endswith(".json"):
                continue
            p = os.path.join(STATE_DIR, name)
            d = load(p)
            kp = d.get("kitty_pid")
            old = now - float(d.get("updated") or 0) > STALE_SECONDS
            if old or (kp and not pid_alive(kp)):
                os.unlink(p)
    except Exception:
        pass


def describe_tool(name, inp):
    if not isinstance(inp, dict):
        inp = {}
    short = name.split("__")[-1] if name.startswith("mcp__") else name
    detail = ""
    if name == "AskUserQuestion":
        qs = inp.get("questions") or []
        if qs and isinstance(qs[0], dict):
            detail = qs[0].get("question") or ""
    elif name == "Bash":
        detail = inp.get("description") or inp.get("command") or ""
    elif "file_path" in inp:
        detail = os.path.basename(str(inp.get("file_path") or ""))
    elif "notebook_path" in inp:
        detail = os.path.basename(str(inp.get("notebook_path") or ""))
    elif "pattern" in inp:
        detail = inp.get("pattern") or ""
    elif "description" in inp:
        detail = inp.get("description") or ""
    elif "url" in inp:
        detail = inp.get("url") or ""
    elif "query" in inp:
        detail = inp.get("query") or ""
    detail = one_line(detail, 80)
    return "%s: %s" % (short, detail) if detail else short


def ask_text(tool, described):
    """'asking: Do you prefer red or blue?' from ASK_TOOLS + describe_tool()."""
    label = ASK_TOOLS.get(tool, "needs input")
    detail = described.split(": ", 1)[1] if ": " in described else ""
    return "%s: %s" % (label, detail) if detail else label


def kitty_bin():
    for c in (
        shutil.which("kitty"),
        "/Applications/kitty.app/Contents/MacOS/kitty",
        "/opt/homebrew/bin/kitty",
        "/usr/local/bin/kitty",
    ):
        if c and os.access(c, os.X_OK):
            return c
    return None


def kitty(*args, capture=False):
    k = kitty_bin()
    if not k:
        return None
    try:
        r = subprocess.run(
            [k, "@", *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        )
        return r.stdout if capture and r.returncode == 0 else None
    except Exception:
        return None


def current_tab_title(wid):
    out = kitty("ls", "--match", "id:%s" % wid, capture=True)
    if not out:
        return None
    try:
        for osw in json.loads(out):
            for tab in osw.get("tabs", []):
                for w in tab.get("windows", []):
                    if str(w.get("id")) == str(wid):
                        return tab.get("title")
    except Exception:
        pass
    return None


def base_title(st, wid, project_dir):
    if st.get("base_title"):
        return st["base_title"]
    t = current_tab_title(wid)
    if t:
        t = GLYPH_SUFFIX_RE.sub("", t)
    if not t or not t.startswith(TITLE_PREFIX):
        t = "%s %s" % (TITLE_PREFIX, os.path.basename(project_dir.rstrip("/")) or "?")
    return t


def set_title(wid, base, state):
    glyph = GLYPHS.get(state or "", "")
    title = "%s %s" % (base, glyph) if glyph else base
    kitty("set-tab-title", "--match", "window_id:%s" % wid, title)


def main():
    wid = os.environ.get("KITTY_WINDOW_ID", "")
    if not wid.isdigit():
        return
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}

    if os.path.exists(DEBUG_FLAG):
        try:
            with open(DEBUG_LOG, "a") as f:
                f.write("%s wid=%s %s\n" % (time.strftime("%H:%M:%S"), wid, raw.strip()))
        except Exception:
            pass

    event = data.get("hook_event_name") or (sys.argv[1] if len(sys.argv) > 1 else "")
    path = os.path.join(STATE_DIR, wid + ".json")
    kitty_pid = os.environ.get("KITTY_PID", "")
    session_id = data.get("session_id") or ""

    prev = load(path)
    # A file from another kitty instance (window ids restart at 1) or another
    # claude session in this window is someone else's: start over.
    if prev and (
        str(prev.get("kitty_pid") or "") != kitty_pid
        or (session_id and prev.get("session_id") and prev.get("session_id") != session_id)
    ):
        prev = {}

    is_agent_pane = os.environ.get("CODING_SESSION_ROLE") == "agent"
    glyphs_on = is_agent_pane and os.environ.get("CODE_SESSION_TAB_GLYPH", "1") != "0"
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()

    if event == "SessionEnd":
        try:
            os.unlink(path)
        except Exception:
            pass
        if glyphs_on and prev.get("base_title"):
            set_title(wid, prev["base_title"], None)
        return

    now = time.time()
    st = dict(prev)
    state = prev.get("state") or "idle"

    if event == "SessionStart":
        prune()
        source = data.get("source") or ""
        if source != "compact":  # auto-compact can land mid-turn: keep state
            state = "idle"
            st.pop("notification", None)
            if source in ("startup", "clear"):
                st.pop("prompt", None)
                st.pop("last_tool", None)
                st.pop("background", None)
    elif event == "UserPromptSubmit":
        state = "working"
        prompt = str(data.get("prompt") or "")
        st.pop("notification", None)
        if prompt.lstrip().startswith("<task-notification>"):
            # A background shell/agent finished and woke the agent: not a
            # user prompt, so keep the real last prompt.
            st["last_tool"] = "background task finished"
        else:
            st["prompt"] = one_line(prompt, PROMPT_MAX)
            st["prompt_at"] = now
            st.pop("last_tool", None)
    elif event == "PreToolUse":
        tool = data.get("tool_name") or "?"
        st["last_tool"] = describe_tool(tool, data.get("tool_input"))
        if tool in ASK_TOOLS:
            state = "needs_input"
            st["notification"] = ask_text(tool, st["last_tool"])
        else:
            state = "working"
            st.pop("notification", None)
    elif event in ("PostToolUse", "PostToolUseFailure"):
        state = "working"
        st.pop("notification", None)
    elif event == "Notification":
        ntype = data.get("notification_type") or ""
        if ntype == "idle_prompt":
            state = "idle"
            st.pop("notification", None)
        elif ntype not in IGNORED_NOTIFICATIONS:
            state = "needs_input"
            msg = one_line(data.get("message") or ntype or "needs input", 160)
            # "Claude needs your permission" says nothing about what for; the
            # tool that is asking is the one PreToolUse just recorded.
            tool = st.get("last_tool") or ""
            if ntype == "permission_prompt" and tool:
                name = tool.split(":", 1)[0]
                msg = ask_text(name, tool) if name in ASK_TOOLS else "permission for " + tool
            st["notification"] = msg
    elif event == "Stop":
        state = "idle"
        st.pop("notification", None)
        last = data.get("last_assistant_message")
        if last:
            st["last_reply"] = one_line(last, PROMPT_MAX)
        # Shells/agents left running in the background: the agent wakes up
        # again when they finish, so "idle" deserves a footnote.
        bg = [t for t in (data.get("background_tasks") or [])
              if isinstance(t, dict) and t.get("status", "running") == "running"]
        if bg:
            first = bg[0]
            st["background"] = "%d bg %s: %s" % (
                len(bg),
                first.get("type") or "task",
                one_line(first.get("description") or first.get("command") or "", 60),
            )
        else:
            st.pop("background", None)
    else:
        return

    changed = state != prev.get("state")
    st.update(
        {
            "state": state,
            "since": now if changed or not prev.get("since") else prev["since"],
            "updated": now,
            "event": event,
            "kitty_window_id": int(wid),
            "kitty_pid": kitty_pid,
            "session_id": session_id or prev.get("session_id", ""),
            "cwd": data.get("cwd") or prev.get("cwd") or "",
            "project_dir": project_dir,
            "agent_pane": is_agent_pane,
        }
    )
    if data.get("permission_mode"):
        st["permission_mode"] = data["permission_mode"]

    if glyphs_on and (changed or event == "SessionStart" or not st.get("base_title")):
        st["base_title"] = base_title(st, wid, project_dir)
        set_title(wid, st["base_title"], state)

    save(path, st)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
