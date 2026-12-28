-- Own only agent notifications; leave Buddy and other applications untouched.
local M = {}
local prefix, settingsKey = "agent-notify:", "agentNotifications.v1"
-- Hammerspoon can decode equal Foundation collections as the same Lua table
-- (including empty arrays/dictionaries). Never mutate the decoded state: rebuild
-- its containers and copy records independently, or pending/order/origins can
-- become one table after a restart. Also discard malformed legacy records.
local function copy(value, parents)
    if type(value) ~= "table" then return value end
    parents = parents or {}
    if parents[value] then return nil end
    parents[value] = true
    local result = {}
    for key, child in pairs(value) do result[key] = copy(child, parents) end
    parents[value] = nil
    return result
end

local function validId(id)
    return type(id) == "string" and #id == 32 and id:match("^[a-f0-9]+$")
end

local function loadState()
    local raw = hs.settings.get(settingsKey)
    if type(raw) ~= "table" then raw = {} end
    local result = { order = {}, pending = {}, origins = {} }
    for id, value in pairs(type(raw.pending) == "table" and raw.pending or {}) do
        if validId(id) and type(value) == "table" and value.id == id
            and type(value.title) == "string" and type(value.sentAt) == "number" then
            result.pending[id] = copy(value)
        end
    end
    for id, value in pairs(type(raw.origins) == "table" and raw.origins or {}) do
        if validId(id) and type(value) == "table" and value.kind == "window"
            and type(value.id) == "number" and type(value.pid) == "number"
            and type(value.bundle) == "string" then
            result.origins[id] = copy(value)
        end
    end
    local seen = {}
    for _, id in ipairs(type(raw.order) == "table" and raw.order or {}) do
        if validId(id) and result.pending[id] and not seen[id] then
            result.order[#result.order + 1], seen[id] = id, true
        end
    end
    -- Older corrupted state may still contain valid notifications but no order.
    local missing = {}
    for id in pairs(result.pending) do
        if not seen[id] then missing[#missing + 1] = id end
    end
    table.sort(missing, function(a, b)
        if result.pending[a].sentAt == result.pending[b].sentAt then return a < b end
        return result.pending[a].sentAt < result.pending[b].sentAt
    end)
    for _, id in ipairs(missing) do result.order[#result.order + 1] = id end
    return result
end

local state = loadState()
local shortcuts = {}
local function save() hs.settings.set(settingsKey, state) end
local function tag(id) return prefix .. id end
local function read(path)
    local file = assert(io.open(path, "r"))
    local value = hs.json.decode(file:read("*a"))
    file:close()
    assert(type(value) == "table" and type(value.id) == "string")
    assert(value.id:match("^[a-f0-9]+$") and #value.id == 32)
    return value
end

local function remove(id)
    for _, notification in ipairs(hs.notify.deliveredNotifications()) do
        if notification:getFunctionTag() == tag(id) then notification:withdraw() end
    end
    state.pending[id] = nil
    for i = #state.order, 1, -1 do
        if state.order[i] == id then table.remove(state.order, i) end
    end
end

local function windowTarget(window, terminal)
    if not window or not terminal then return nil end
    local app = window:application()
    if app:bundleID() == terminal.bundle and app:pid() == terminal.pid then
        return { kind = "window", id = window:id(), bundle = terminal.bundle, pid = terminal.pid }
    end
end

local function findTarget(payload)
    if payload.t3 then
        local url = payload.t3.url
        if type(url) == "string" and url:match("^t3code://threads/[a-fA-F0-9%-]+/[a-fA-F0-9%-]+$") then
            return { kind = "t3", url = url, desktopPID = payload.t3.desktopPID }
        end
        return nil
    end
    local origin = state.origins[payload.id]
    if origin and payload.terminal and origin.pid == payload.terminal.pid then
        return origin
    end
    -- CLI Codex puts its chat title in the terminal title. Match only one window;
    -- never choose an arbitrary terminal or the foreground app at completion.
    if payload.terminal and payload.sessionTitle and payload.sessionTitle ~= "" then
        local found
        for _, window in ipairs(hs.window.allWindows()) do
            local target = windowTarget(window, payload.terminal)
            local title = window:title()
            if target and (title == payload.sessionTitle
                or title:find(payload.sessionTitle .. " | ", 1, true)) then
                if found then return nil end
                found = target
            end
        end
        if found then return found end
    end
    -- Official local-chat link also works when a CLI window cannot be identified.
    if payload.agent == "codex" and type(payload.threadID) == "string"
        and payload.threadID:match("^[a-fA-F0-9%-]+$") then
        return { kind = "codex", threadID = payload.threadID }
    end
end

function M.capture(path)
    local payload = read(path)
    local target = windowTarget(hs.window.frontmostWindow(), payload.terminal)
    if target then
        target.capturedAt = hs.timer.secondsSinceEpoch()
        state.origins[payload.id] = target
        -- Keep prompt captures bounded without disturbing pending notifications.
        local entries = {}
        for id, value in pairs(state.origins) do
            entries[#entries + 1] = { id = id, at = value.capturedAt or 0 }
        end
        table.sort(entries, function(a, b) return a.at > b.at end)
        for i = 201, #entries do state.origins[entries[i].id] = nil end
        save()
    end
end

function M.open(id)
    local payload = state.pending[id]
    if not payload then return end
    local target = payload.target or findTarget(payload)
    if target and target.kind == "window" then
        local window = hs.window.get(target.id)
        if window and window:application():pid() == target.pid
            and window:application():bundleID() == target.bundle then
            window:unminimize()
            if window:focus() then remove(id); save(); return end
        end
    elseif target and target.kind == "t3" then
        local task = hs.task.new("/usr/bin/open", function(code)
            local function finished(ok)
                if ok then remove(id); save()
                else hs.alert.show("Could not focus T3 Code; notification kept") end
            end
            if code ~= 0 then finished(false); return end
            -- Nix Electron can have a broken NSRunningApplication identity
            -- (pid -1). OmniWM retains the real window/PID and can reveal its
            -- workspace. Query the resulting focus instead of trusting exit 0.
            local ctl = os.getenv("HOME") .. "/.nix-profile/bin/omniwmctl"
            if hs.fs.attributes(ctl) then
                local function run(args, callback)
                    M.focusTask = hs.task.new(ctl, callback, args)
                    if not M.focusTask or not M.focusTask:start() then finished(false) end
                end
                local function decode(output)
                    local ok, value = pcall(hs.json.decode, output)
                    if ok and value and value.ok and value.result then
                        return value.result.payload
                    end
                end
                run({ "query", "windows", "--json" }, function(status, output)
                    local data = status == 0 and decode(output)
                    local match
                    for _, window in ipairs(data and data.windows or {}) do
                        if window.pid == target.desktopPID then
                            if match then finished(false); return end
                            match = window
                        end
                    end
                    if not match then finished(false); return end
                    run({ "window", "navigate", match.id }, function(result)
                        if result ~= 0 then finished(false); return end
                        hs.timer.doAfter(0.3, function()
                            run({ "query", "focused-window", "--json" }, function(rc, out)
                                local focus = rc == 0 and decode(out)
                                finished(focus and focus.window and focus.window.id == match.id)
                            end)
                        end)
                    end)
                end)
            else
                local app = target.desktopPID and hs.application.applicationForPID(target.desktopPID)
                if app then app:activate(true) end
                hs.timer.doAfter(0.3, function()
                    local window = hs.window.frontmostWindow()
                    finished(window and window:application():pid() == target.desktopPID)
                end)
            end
        end, { target.url })
        M.openTask = task
        if task and task:start() then return end
    elseif target and target.kind == "codex" then
        local task = hs.task.new("/usr/bin/open", function(code)
            if code == 0 then remove(id); save()
            else hs.alert.show("Could not open the Codex chat") end
        end, { "-b", "com.openai.codex", "codex://threads/" .. target.threadID })
        M.openTask = task
        if task and task:start() then return end
    end
    -- Retain the notification on failure so Option+N can still acknowledge it.
    hs.alert.show("The agent's original window is closed or could not be identified")
end

local function register(id)
    hs.notify.register(tag(id), function() M.open(id) end)
end

function M.send(path)
    local payload = read(path)
    assert(type(payload.title) == "string")
    remove(payload.id) -- One unread notification per conversation.
    payload.target = findTarget(payload)
    payload.sentAt = hs.timer.secondsSinceEpoch()
    state.pending[payload.id] = payload
    state.order[#state.order + 1] = payload.id
    while #state.order > 100 do remove(state.order[1]) end
    register(payload.id)
    hs.notify.new(tag(payload.id), {
        title = payload.title, informativeText = "Finished responding",
        actionButtonTitle = "Open", autoWithdraw = false,
        alwaysPresent = true, withdrawAfter = 0,
    }):send()
    save()
end

local function latest()
    local delivered = {}
    for _, notification in ipairs(hs.notify.deliveredNotifications()) do
        delivered[notification:getFunctionTag()] = true
    end
    for i = #state.order, 1, -1 do
        local id = state.order[i]
        local payload = state.pending[id]
        if payload and (delivered[tag(id)] or hs.timer.secondsSinceEpoch() - payload.sentAt < 2) then
            return id
        end
        -- A notification dismissed with the mouse must not consume a shortcut.
        remove(id)
    end
    save()
end

function M.dismissLatest()
    local id = latest()
    if id then remove(id); save() end
end

function M.openLatest()
    local id = latest()
    if id then M.open(id) end
end

function M.bind()
    if #shortcuts > 0 then return end
    shortcuts[1] = hs.hotkey.bind({ "alt" }, "n", M.dismissLatest)
    shortcuts[2] = hs.hotkey.bind({ "alt", "shift" }, "n", M.openLatest)
end

-- Restore callbacks and ordering after Hammerspoon reload/restart.
for _, id in ipairs(state.order) do register(id) end
save()
return M
