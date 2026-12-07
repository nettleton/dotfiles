-- Bring nvim back with its buffers and windows after a Rex server restart.
-- https://www.superlogical.com/rex/docs/customize/resume-rules#example-neovim-sessions
--
-- Each time a session is saved, report `nvim -S <file>` to Rex (OSC 7577).
-- Rex trusts only session files under ~/.local/state/nvim/sessions
-- (resume.trust.nvim-session in ~/.config/rex/init.lua), since -S runs the
-- file as a script. A code-session's nvim pane saves its session as you work,
-- and its report keeps `--listen <socket>` so the agent's
-- CODING_SESSION_NVIM_SOCK still reaches it.

-- Rex's token for this terminal. Keep it from everything nvim starts.
local token = vim.env.OSC7577_TOKEN
vim.env.OSC7577_TOKEN = nil
if not token then return end

local sessions_dir = vim.fn.expand("~/.local/state/nvim/sessions")
local group = vim.api.nvim_create_augroup("rex_session", { clear = true })

vim.api.nvim_create_autocmd("SessionWritePost", {
  group = group,
  callback = function()
    local file = vim.v.this_session
    if not vim.startswith(file, sessions_dir .. "/") then return end
    local argv = { "nvim", "-S", file }
    local sock = vim.env.CODING_SESSION_NVIM_SOCK
    if sock and vim.tbl_contains(vim.fn.serverlist(), sock) then
      vim.list_extend(argv, { "--listen", sock })
    end
    for i, arg in ipairs(argv) do argv[i] = vim.base64.encode(arg) end
    -- This process is Neovim's server. The terminal runs its parent, the TUI.
    local body = ("pid=%d:time=%d:argv=%s"):format(
      vim.uv.os_getppid(), os.time(), table.concat(argv, ","))
    local mac = vim.fn.sha256(body .. ":" .. token)
    io.stderr:write("\27]7577;", body, ":mac=", mac, "\27\\")
  end,
})

-- Only a code-session's nvim pane saves on its own. The file is keyed by the
-- agent's block, like the rest of the session's wiring, and csx deletes it.
local agent = vim.env.CODING_SESSION_AGENT_REX_BLOCK
if vim.env.CODING_SESSION_ROLE ~= "nvim" or not agent then return end
local file = ("%s/code-session-%s.vim"):format(sessions_dir, agent:gsub("^block:", ""))

-- A restored :terminal would start a new shell, and empty windows are noise.
vim.opt.sessionoptions:remove({ "blank", "terminal" })

-- Rex stops nvim without warning when its server restarts, so there's no
-- exit to save on: save shortly after the layout or the buffer list changes.
local pending = false
vim.api.nvim_create_autocmd(
  { "BufEnter", "BufDelete", "WinNew", "WinClosed", "TabNew", "TabClosed", "VimResized", "FocusLost" },
  {
    group = group,
    callback = function()
      if pending then return end
      pending = true
      vim.defer_fn(function()
        pending = false
        vim.fn.mkdir(sessions_dir, "p")
        vim.cmd("silent! mksession! " .. vim.fn.fnameescape(file))
      end, 1000)
    end,
  }
)
