function __mirror_relpath -d "Print a path relative to \$HOME, for mirroring to the same place on another machine"
    set -l p $argv[1]
    string match -q -- '/*' $p; or set p $PWD/$p
    set p (path normalize -- $p)
    if not string match -q -- "$HOME/*" $p
        echo "not under \$HOME: $p" >&2
        return 1
    end
    string replace -- "$HOME/" "" $p
end
