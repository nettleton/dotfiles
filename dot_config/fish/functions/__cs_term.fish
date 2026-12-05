# Which terminal this shell is running in, for code-session/csx: prints
# "rex" or "kitty" and succeeds, or fails when it's neither (or we can't tell).
#
# Rex wins when both look set: a Rex server started from a kitty shell (any
# `rex` command auto-starts one) hands KITTY_WINDOW_ID down to every terminal
# it opens, but REX_BLOCK is only ever set by Rex itself, per terminal.
function __cs_term --description "Print the terminal this shell runs in: rex or kitty"
    if test -n "$REX_BLOCK"
        echo rex
    else if test -n "$KITTY_WINDOW_ID"
        echo kitty
    else
        return 1
    end
end
