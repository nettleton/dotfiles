function cpwm -d "Copy files from local to work machine"
    # cpwm <src> <dest>  explicit remote destination (original form)
    # cpwm <path>        mirror to the same $HOME-relative path (see scpto)
    if test (count $argv) -eq 2
        scp "$argv[1]" "$WORK_USER@$WORK_MAC_STUDIO:$argv[2]"
    else
        scpto $WORK_MAC_STUDIO $argv
    end
end
