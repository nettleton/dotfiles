-- status-notify.lua: turn Program Status reports (OSC 7501) from any terminal
-- in any session into macOS notifications, so a blocked or failed agent or
-- build reaches you when Rex isn't in front.
--
-- Run by the io.nettleton.rex-status-notify LaunchAgent as
--   rex do ~/.config/rex/scripts/status-notify.lua --all [states=blocked,error,done]
-- `states` picks which states notify (default: blocked,error). Claude Code
-- reports `done` at the end of every turn, so leave it out unless you want a
-- notification per reply.
--
-- Rex has no push to its iOS app yet ("planned" in its docs), so this only
-- covers the Mac running it.
--
-- Rex docs: https://www.superlogical.com/rex/docs/automate/lua-events and
-- https://www.superlogical.com/rex/docs/build/program-status

local wanted = {}
for s in string.gmatch(rex.args.states or "blocked,error", "[^,%s]+") do
  wanted[s] = true
end

local B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

-- msg/title are base64 on the wire. Decode them if Rex hands them over still
-- encoded; anything that doesn't look like base64 is used as it is.
local function text(v)
  if type(v) ~= "string" or v == "" then
    return ""
  end
  if not v:match("^[A-Za-z0-9+/]+=*$") or #v < 4 then
    return v
  end
  -- Plain arithmetic, no bit operators: works whatever Lua version Rex embeds.
  local out, acc, nbits = {}, 0, 0
  for c in v:gsub("=", ""):gmatch(".") do
    acc = acc * 64 + (B64:find(c, 1, true) - 1)
    nbits = nbits + 6
    if nbits >= 8 then
      nbits = nbits - 8
      local p = 2 ^ nbits
      out[#out + 1] = string.char(math.floor(acc / p))
      acc = acc % p
    end
  end
  local decoded = table.concat(out)
  -- Not text after all (control characters): keep the original.
  for i = 1, #decoded do
    local b = decoded:byte(i)
    if b < 32 or b == 127 then
      return v
    end
  end
  return decoded
end

local LABEL = {
  blocked = "needs you",
  error = "failed",
  done = "finished",
}

-- One notification per record per state: a program that re-reports the
-- same state (a new msg while still blocked) doesn't notify again.
local last = {}

local function notify(title, body)
  rex.exec{
    "osascript", "-e",
    string.format("display notification %q with title %q", body, title),
  }
end

rex.on("terminal.program_status_changed", function(ctx, ev)
  local record = ev.record or {}
  local state = record.state
  local key = (ctx.block_id or "?") .. "/" .. (ev.id or "")
  if state == last[key] then
    return
  end
  last[key] = state
  if not wanted[state] then
    return
  end

  local session = "Rex"
  local ok, view = pcall(rex.session.view, {})
  if ok and type(view) == "table" and view.label and view.label ~= "" then
    session = view.label
  end

  local app = record.app or "A program"
  local msg = text(record.msg)
  local title = string.format("%s: %s %s", session, app, LABEL[state] or state)
  notify(title, msg ~= "" and msg or title)
end)

rex.on("terminal.program_status_removed", function(ctx, ev)
  for _, id in ipairs(ev.ids or {}) do
    last[(ctx.block_id or "?") .. "/" .. id] = nil
  end
end)
