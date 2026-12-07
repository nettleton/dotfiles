# When this terminal's agent has keys, it's one lent from another Mac (ssh -A,
# or rex-forward-agent there for Rex terminals), so you're working from there
# and 1Password's dialogs here would appear on a screen nobody is at. ssh
# (~/.ssh/config) and commit signing (git-ssh-sign) follow the lent agent on
# their own; this does the same for the op CLI and its shell plugins. It checks
# before every command, since a Rex shell outlives the forward. Without
# biometric unlock, `eval (op signin)` asks for the account password here.
function __op_biometric_follow_agent --on-event fish_preexec
    if ssh-add -l >/dev/null 2>&1
        set -gx OP_BIOMETRIC_UNLOCK_ENABLED false
    else
        set -e OP_BIOMETRIC_UNLOCK_ENABLED
    end
end
