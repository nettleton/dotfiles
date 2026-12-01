function wmcp -d "Copy files from work machine to local"
    # wmcp <src> <dest>  explicit remote source (original form)
    # wmcp <path>        fetch the same $HOME-relative path (see scpfrom)
    if test (count $argv) -eq 2
        scp "$WORK_USER@$WORK_MAC_STUDIO:$argv[1]" "$argv[2]"
    else
        scpfrom $WORK_MAC_STUDIO $argv
    end
end
