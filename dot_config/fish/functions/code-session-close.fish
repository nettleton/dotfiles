function code-session-close -d "Tear down the current coding session: nvim, agent, and all three panes (kitty or Rex)"
    # Optional: `csx --rm` (or `cs rm .`) also removes the managed worktree.
    set -l do_rm 0
    if contains -- --rm $argv
        set do_rm 1
    end
    # The worktree helpers live in code-session.fish; a plain terminal/nvim pane
    # may not have autoloaded them yet. The file only defines functions, so
    # sourcing it is side-effect free.
    if test $do_rm -eq 1; and not functions -q __cs_remove_worktree
        source $__fish_config_dir/functions/code-session.fish 2>/dev/null
    end

    # 1. Only act inside a kitty window or Rex terminal; otherwise there is
    #    nothing to tear down. Rex has its own path (__csx_rex, below).
    switch (__cs_term)
        case rex
            __csx_rex $do_rm
            return
        case kitty
        case '*'
            test $do_rm -eq 1; and __cs_remove_worktree
            return 0
    end

    # Gather the current tab's structure in one kitty call. The helper locates the
    # tab containing $KITTY_WINDOW_ID and prints, for each of its windows, whether
    # it is nvim, whether it has a non-shell (job) foreground process, its nvim
    # listen socket, the job's name, and the job's foreground pids.
    set -l info (kitty @ ls 2>/dev/null | python3 -c '
import json, sys

wid = int(sys.argv[1])
SHELLS = {"fish", "zsh", "bash", "sh", "dash", "-fish", "-zsh", "-bash", "-sh"}

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(3)

def base(p):
    return p.rsplit("/", 1)[-1]

tab = oswid = None
for osw in data:
    for t in osw.get("tabs", []):
        for w in t.get("windows", []):
            if w.get("id") == wid:
                tab, oswid = t, osw.get("id")
                break
        if tab:
            break
    if tab:
        break

if not tab:
    sys.exit(3)

print("TITLE\t" + tab.get("title", ""))
for w in tab.get("windows", []):
    procs = w.get("foreground_processes", [])
    is_nvim = 0
    job = 0
    sock = "-"
    name = "-"
    pids = []
    for p in procs:
        cl = p.get("cmdline") or []
        if not cl:
            continue
        b = base(cl[0])
        if b == "nvim" or b.startswith("nvim"):
            is_nvim = 1
            for i, a in enumerate(cl):
                if a == "--listen" and i + 1 < len(cl):
                    sock = cl[i + 1]
        elif b not in SHELLS:
            job = 1
            if name == "-":
                name = b
            if p.get("pid"):
                pids.append(str(p["pid"]))
    if is_nvim and sock == "-":
        sock = "/tmp/nvim-%s-%s.sock" % (oswid, tab.get("id"))
    cur = 1 if w.get("id") == wid else 0
    print("WIN\t%d\t%d\t%d\t%d\t%s\t%s\t%s" % (
        w.get("id"), cur, is_nvim, job, sock, name, ",".join(pids) or "-"))
' $KITTY_WINDOW_ID)

    # Could not read the tab (no remote control, not in kitty, etc.) -> do nothing.
    if test (count $info) -eq 0
        return 0
    end

    # Parse the helper output.
    set -l title ""
    set -l nvim_socks
    set -l all_window_ids
    set -l current_id
    set -l job_windows   # non-current, non-nvim windows with a running job: "id|name|pids"
    for line in $info
        set -l f (string split \t -- $line)
        switch $f[1]
            case TITLE
                set title $f[2]
            case WIN
                set -l id $f[2]
                set -l cur $f[3]
                set -l is_nvim $f[4]
                set -l job $f[5]
                set -l sock $f[6]
                set -l pname $f[7]
                set -l pids $f[8]
                set -a all_window_ids $id
                test "$cur" = 1; and set current_id $id
                test "$is_nvim" = 1; and set -a nvim_socks $sock
                if test "$job" = 1; and test "$cur" != 1
                    set -a job_windows "$id|$pname|$pids"
                end
        end
    end

    # 1 (cont). If this isn't a coding session, do nothing (but still honor --rm,
    # e.g. a plain tab that happens to be cd'd into a managed worktree).
    if not string match -q "Coding Session:*" -- $title; and test (count $nvim_socks) -eq 0
        test $do_rm -eq 1; and __cs_remove_worktree
        return 0
    end

    # 3 (gated first, before anything is torn down). The agent is fine to close when
    # idle; only warn if it's actively working. Busy means either:
    #  - the code-session-state hook (~/.claude/hooks/code-session-state.py) says
    #    "working" for that window, or
    #  - the screen shows a turn in flight: Claude Code's spinner line
    #    ("✳ Ionizing… (16s · ↓ 228 tokens)", "⎿ Running… (14s"), its
    #    "ctrl+b to run in background" hint, or codex's "esc to interrupt".
    #    (Claude Code no longer prints "esc to interrupt"; a finished turn's
    #    "✻ Worked for 5s" has no ellipsis, so it doesn't match.)
    # Same test as the Alfred `cs` filter's BUSY_RE.
    set -l busy_re (__csx_busy_re)
    for w in $job_windows
        set -l p (string split '|' -- $w)
        # The hook's file only counts if this kitty instance wrote it (window ids
        # restart when kitty restarts).
        set -l hook_busy 0
        set -l state_file ~/.cache/code-session/state/$p[1].json
        if test -f $state_file
            set -l st (string collect <$state_file)
            if string match -qr '"state":\s*"working"' -- $st
                and string match -q "*\"kitty_pid\": \"$KITTY_PID\"*" -- $st
                set hook_busy 1
            end
        end
        set -l screen (kitty @ get-text --match id:$p[1] --extent screen 2>/dev/null)
        if test $hook_busy -eq 1; or string match -qr -- $busy_re $screen
            __csx_confirm_busy (test "$p[2]" != "-"; and echo $p[2]; or echo "the agent"); or return 1
            break
        end
    end

    echo "Tearing down coding session: $title"

    # 2. Safely quit nvim (prompts save / discard / cancel per modified buffer).
    __csx_quit_nvim $nvim_socks; or return 1

    # 4. Gracefully stop the agent (and any other pane job).
    set -l job_pids
    for w in $job_windows
        set -l p (string split '|' -- $w)
        set -a job_pids (string split ',' -- $p[3])
    end
    __csx_stop_pids $job_pids

    # --rm: now that nvim has quit and the agent has stopped, the worktree is free
    # to remove. __cs_remove_worktree steps the shell out to the main worktree and
    # confirms before discarding a dirty tree; if the user declines, keep the
    # worktree but still close the session panes below.
    if test $do_rm -eq 1
        __cs_remove_worktree; or echo "code-session: worktree kept; closing session panes"
    end

    # Close every pane. Do the window we're sitting in last, since that ends this shell.
    for id in $all_window_ids
        test "$id" = "$current_id"; and continue
        kitty @ close-window --match id:$id >/dev/null 2>&1
    end
    if test -n "$current_id"
        kitty @ close-window --match id:$current_id >/dev/null 2>&1
    end
end

# ---- helpers shared by the kitty and Rex paths ----------------------------
# (Defined in this file, so they exist once code-session-close is autoloaded.)

function __csx_busy_re --description "Regex for an agent screen with a turn in flight"
    # Claude Code's spinner line ("✳ Ionizing… (16s · ↓ 228 tokens)",
    # "⎿ Running… (14s"), its "ctrl+b to run in background" hint, or codex's
    # "esc to interrupt". (Claude Code no longer prints "esc to interrupt"; a
    # finished turn's "✻ Worked for 5s" has no ellipsis, so it doesn't match.)
    # Same test as the Alfred `cs` filter's BUSY_RE.
    echo '(?i)esc to interrupt|^\s*[^\w\s]\s+\w[\w\' -]*…\s*\(\d|ctrl\+b to run in background'
end

function __csx_confirm_busy --argument-names who --description "Ask before closing a working agent; fails if declined"
    read -l -P "$who appears to be working. Close anyway? [y/N]: " ans
    if not string match -qr '^[yY]' -- "$ans"
        echo "Cancelled. Session left open."
        return 1
    end
end

function __csx_quit_nvim --description "Quit each nvim (by socket), prompting per modified buffer; fails if cancelled"
    # For every modified, named buffer prompt save / discard / cancel; save the
    # chosen ones, then let nvim quit itself (qall!) and wait for it to exit
    # before its pane is removed.
    for sock in $argv
        # Skip sockets that don't answer (nvim already gone).
        if not nvim --server "$sock" --remote-expr '1' >/dev/null 2>&1
            continue
        end

        set -l modjson (nvim --server "$sock" --remote-expr 'luaeval("vim.json.encode((function() local t={} for _,b in ipairs(vim.api.nvim_list_bufs()) do if vim.api.nvim_buf_is_loaded(b) and vim.bo[b].modified and vim.bo[b].buftype==[[]] then t[#t+1]={b,vim.api.nvim_buf_get_name(b)} end end return t end)())")' 2>/dev/null)

        set -l mods (printf '%s' "$modjson" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    d = []
for e in d:
    print(str(e[0]) + chr(9) + (e[1] or ""))
' 2>/dev/null)

        for m in $mods
            set -l parts (string split \t -- $m)
            set -l bufnr $parts[1]
            set -l name $parts[2]
            if test -n "$name"
                read -l -P "Save changes to '$name'? [Y]es / [n]o (discard) / [c]ancel: " ans
            else
                read -l -P "Unnamed buffer #$bufnr has unsaved changes. [d]iscard / [c]ancel: " ans
                set ans (test -n "$ans"; and echo $ans; or echo c)
            end
            switch (string lower -- "$ans")
                case c cancel
                    echo "Cancelled. Session left open."
                    return 1
                case n no d discard
                    # leave it; qall! will discard
                case '*'
                    # default / yes -> save (named buffers only)
                    if test -n "$name"
                        nvim --server "$sock" --remote-expr "execute('lua vim.api.nvim_buf_call($bufnr, function() vim.cmd[[write]] end)')" >/dev/null 2>&1
                    end
            end
        end

        # Everything the user wanted saved is written; let nvim quit itself.
        nvim --server "$sock" --remote-send ':qall!<CR>' >/dev/null 2>&1
        # Wait (up to ~3s) for nvim to finish shutting down.
        for i in (seq 1 15)
            nvim --server "$sock" --remote-expr '1' >/dev/null 2>&1; or break
            sleep 0.2
        end
    end
end

function __csx_stop_pids --description "SIGTERM pids and wait (up to ~3s) for them to exit"
    # claude and codex both run a clean shutdown on SIGTERM. Waiting means the
    # pane close only ever lands on an idle shell rather than killing live work.
    set -l pids (string match -rv -- '^(-|)$' $argv)
    test (count $pids) -eq 0; and return 0
    kill -TERM $pids 2>/dev/null
    for i in (seq 1 15)
        set -l alive 0
        for pid in $pids
            kill -0 $pid 2>/dev/null; and set alive 1
        end
        test $alive -eq 0; and break
        sleep 0.2
    end
end

function __csx_tty_jobs --argument-names tty --description "Foreground non-shell pids on a tty"
    # The foreground process group of a terminal is what kitty reports as its
    # foreground_processes: `+` in ps's STAT column. Shells are left alone.
    test -n "$tty"; or return
    ps -t (string replace -r '^/dev/' '' -- "$tty") -o pid=,stat=,comm= 2>/dev/null | while read -l pid stat comm
        string match -q '*+*' -- "$stat"; or continue
        switch (string replace -r '.*/' '' -- "$comm")
            case fish zsh bash sh dash -fish -zsh -bash -sh
                continue
        end
        echo $pid
    end
end

function __csx_rex --argument-names do_rm --description "csx for a coding session in Rex"
    # Load the session's wiring: CODING_SESSION_*_REX_BLOCK and the nvim socket.
    # The nvim/terminal panes carry the agent's block ID in their environment;
    # the agent pane's own REX_BLOCK is the key.
    set -l reg "$HOME/.cache/code-session/rex"
    set -l agent "$CODING_SESSION_AGENT_REX_BLOCK"
    test -n "$agent"; or set agent "$REX_BLOCK"
    set -l uuid (string replace -r '^block:' '' -- "$agent")
    set -l file "$reg/$uuid.fish"
    if not test -f "$file"
        # Not a coding session (but still honor --rm, e.g. a plain pane that
        # happens to be cd'd into a managed worktree).
        test "$do_rm" -eq 1; and __cs_remove_worktree
        return 0
    end
    source "$file"
    set -l agent_block "$CODING_SESSION_AGENT_REX_BLOCK"
    set -l panes $agent_block $CODING_SESSION_NVIM_REX_BLOCK $CODING_SESSION_TERMINAL_REX_BLOCK
    set -l in_agent 0
    test "$REX_BLOCK" = "$agent_block"; and set in_agent 1

    # The agent's foreground job, found through its tty (recorded at build
    # time, refreshed by conf.d after a restart). Run from the agent pane
    # itself there is no job: you're at its shell.
    set -l agent_pids
    if test $in_agent -eq 0; and test -f "$reg/$uuid.tty"
        set agent_pids (__csx_tty_jobs (string trim <"$reg/$uuid.tty"))
    end

    # 3 (gated first, before anything is torn down): warn only if it's working,
    # per the code-session-state hook or the agent's screen.
    if test (count $agent_pids) -gt 0
        set -l hook_busy 0
        set -l state_file ~/.cache/code-session/rex-state/$uuid.json
        if test -f $state_file
            string match -qr '"state":\s*"working"' -- (string collect <$state_file); and set hook_busy 1
        end
        set -l screen (rex capture -b "$agent_block" --trim 2>/dev/null | tail -n 60)
        if test $hook_busy -eq 1; or string match -qr -- (__csx_busy_re) $screen
            __csx_confirm_busy (ps -o comm= -p $agent_pids[1] 2>/dev/null | string replace -r '.*/' ''); or return 1
        end
    end

    echo "Tearing down coding session: $CODING_SESSION_TITLE"

    # 2. Safely quit nvim.
    __csx_quit_nvim "$CODING_SESSION_NVIM_SOCK"; or return 1

    # 4. Gracefully stop the agent.
    __csx_stop_pids $agent_pids

    if test "$do_rm" -eq 1
        __cs_remove_worktree; or echo "code-session: worktree kept; closing session panes"
    end

    rm -f "$file" "$reg/$uuid.tty" ~/.local/state/nvim/sessions/code-session-$uuid.vim

    # Close every pane. Do the one we're sitting in last, since that ends this shell.
    for b in $panes
        test -n "$b"; and test "$b" != "$REX_BLOCK"; or continue
        rex block close "$b" >/dev/null 2>&1
    end
    if contains -- "$REX_BLOCK" $panes
        rex block close "$REX_BLOCK" >/dev/null 2>&1
    end
end
