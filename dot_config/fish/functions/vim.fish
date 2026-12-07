#!/usr/bin/env fish

function vim
  # The scratch/notes tabs are kitty's; elsewhere (Rex) kitty's active tab says
  # nothing about this terminal.
  set activeTabTitle
  if test -n "$KITTY_WINDOW_ID"
    set activeTabTitle (kitty @ --to unix:/tmp/kitty ls | jq -r '.[] | select(.is_active == true) | .tabs[] | select(.is_active == true) | .title')
  end

  set fullPathToFile "$PWD/$argv"
  if string match -rq '^/.*' (dirname "$argv")
    set fullPathToFile "$argv"
  end

  switch $activeTabTitle
    case scratch
      nvim --server /tmp/scratch_editor --remote-silent "$fullPathToFile"
      kitty @ --to unix:/tmp/kitty focus-window --match 'title:scratch'
    case notes
      nvim --server /tmp/notes_spacevim_nvim_server --remote-silent "$fullPathToFile"
      kitty @ --to unix:/tmp/kitty focus-window --match 'title:notes'
    case '*'
      echo "$argv[1]" | grep -iq 'Documents/Notes' ; and nvim --listen /tmp/notes_spacevim_nvim_server "$fullPathToFile" ; or nvim "$fullPathToFile"
  end
end
