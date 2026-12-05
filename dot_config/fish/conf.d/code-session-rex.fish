# code-session under Rex: give every pane of a coding session its variables
# back after a Rex server restart.
#
# Rex restores sessions, windows and panes with the same IDs, and resumes
# Claude Code in place, but a resumed program starts with the environment of
# a new terminal. `code-session` writes the session's wiring to
# ~/.cache/code-session/rex/<agent block uuid>.fish; this re-exports it.
#
#   nvim/terminal panes  have CODING_SESSION_AGENT_REX_BLOCK (and their role)
#                        from `rex split --env`, which Rex saves with the
#                        terminal, so they find the file by that.
#   agent pane           has nothing saved; its own REX_BLOCK is the key.
#
# conf.d runs for every fish, including the `fish -c 'claude --resume …'`
# Rex uses to bring Claude Code back, so the agent sees the variables too.
# The agent pane's tty is recorded on the way, since it can change across a
# restart and csx needs it to stop the agent cleanly.
test -n "$REX_BLOCK"; or return

set -l __cs_reg "$HOME/.cache/code-session/rex"
set -l __cs_agent "$CODING_SESSION_AGENT_REX_BLOCK"
test -n "$__cs_agent"; or set __cs_agent "$REX_BLOCK"
set -l __cs_file "$__cs_reg/"(string replace -r '^block:' '' -- "$__cs_agent")".fish"
test -f "$__cs_file"; or return

source "$__cs_file"
if test "$REX_BLOCK" = "$CODING_SESSION_AGENT_REX_BLOCK"
    set -gx CODING_SESSION_ROLE agent
    set -gx TEAMCITY_RO 1
    if isatty stdin
        tty >(string replace -r '\.fish$' '.tty' -- "$__cs_file") 2>/dev/null
    end
end
