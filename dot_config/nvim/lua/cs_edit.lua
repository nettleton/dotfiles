-- The nvim half of cs-edit (~/.local/bin/cs-edit), the EDITOR in a coding
-- session's agent and terminal panes. cs-edit calls these over the session's
-- --listen socket: open() puts each file in a new tab and returns the buffer
-- numbers; pending() counts those still shown in a window. cs-edit waits
-- until it's 0, so :wq, :q or closing the tab all count as done.
local M = {}

local function find_buf(path)
  for _, b in ipairs(vim.api.nvim_list_bufs()) do
    if vim.api.nvim_buf_get_name(b) == path then
      return b
    end
  end
end

-- paths are absolute (nvim's cwd isn't the caller's). Returns "1,2", or ""
-- if a file couldn't be opened, so cs-edit falls back to a plain nvim.
function M.open(paths)
  local bufs = {}
  for _, path in ipairs(paths) do
    local existing = find_buf(path)
    if not pcall(vim.cmd.tabedit, vim.fn.fnameescape(path)) then
      return ""
    end
    local buf = vim.api.nvim_get_current_buf()
    if not existing then
      -- Gone when its tab closes, so the next commit message starts fresh.
      vim.bo[buf].bufhidden = "wipe"
    elseif not vim.bo[buf].modified then
      -- Already loaded (an earlier edit, or open elsewhere): reread it.
      pcall(vim.cmd, "silent edit")
    end
    table.insert(bufs, buf)
  end
  vim.cmd.redraw()
  return table.concat(bufs, ",")
end

function M.pending(bufs)
  local n = 0
  for _, b in ipairs(bufs) do
    if #vim.fn.win_findbuf(b) > 0 then
      n = n + 1
    end
  end
  return n
end

return M
