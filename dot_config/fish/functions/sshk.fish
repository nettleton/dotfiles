# ssh through kitty's ssh kitten when in kitty; anywhere else (Rex) plain ssh,
# since the kitten refuses to run outside a kitty window.
function sshk --wraps ssh
  if test -n "$KITTY_WINDOW_ID"
    kitty +kitten ssh $argv
  else
    ssh $argv
  end
end
