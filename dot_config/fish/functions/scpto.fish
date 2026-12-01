function scpto -d "Copy local paths to the same \$HOME-relative location on another host"
    if test (count $argv) -lt 2
        echo "usage: scpto <host> <path>..." >&2
        return 2
    end
    set -l host $argv[1]
    set -l rc 0
    for p in $argv[2..]
        set -l rel (__mirror_relpath $p); or begin
            set rc 1
            continue
        end
        # Remote paths without a leading / are relative to the remote user's
        # home, so differing usernames/home dirs just work (User comes from
        # ~/.ssh/config). Target the parent dir so an existing remote
        # directory isn't copied into itself (dir/dir).
        scp -r -- $p "$host:"(path dirname -- $rel)/; or set rc 1
    end
    return $rc
end
