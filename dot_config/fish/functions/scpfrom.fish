function scpfrom -d "Copy paths from another host to the same \$HOME-relative location locally"
    if test (count $argv) -lt 2
        echo "usage: scpfrom <host> <path>..." >&2
        return 2
    end
    set -l host $argv[1]
    set -l rc 0
    for p in $argv[2..]
        set -l rel (__mirror_relpath $p); or begin
            set rc 1
            continue
        end
        set -l dest $HOME/(path dirname -- $rel)
        mkdir -p -- $dest
        # Remote path is relative to the remote user's home (see scpto).
        scp -r -- "$host:$rel" $dest/; or set rc 1
    end
    return $rc
end
