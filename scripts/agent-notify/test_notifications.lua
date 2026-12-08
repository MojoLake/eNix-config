-- Run with hs -c 'dofile(".../test_notifications.lua")'. All effects are mocked.
local source = debug.getinfo(1, "S").source:sub(2):match("(.*/)") .. "notifications.lua"
local saved, payload, now = nil, nil, 100
local callbacks, delivered, bindings, windows = {}, {}, {}, {}
local focused, front, alerts, opened = nil, nil, {}, {}
local function window(id, title, pid, bundle)
    return {
        id = function() return id end,
        title = function() return title end,
        application = function() return { pid = function() return pid end,
            bundleID = function() return bundle end } end,
        unminimize = function() end,
        focus = function(self) focused = id; return self end,
    }
end
local activationOK, activatedPID = true, nil
local fake = {
    fs = { attributes = function() return nil end },
    application = { applicationForPID = function(pid)
        return { activate = function() activatedPID = pid; if activationOK then front = window(42, "T3", pid, "com.github.Electron") else front = nil end; return activationOK end }
    end },
    settings = { get = function() return saved end, set = function(_, v) saved = v end },
    timer = { secondsSinceEpoch = function() return now end, doAfter = function(_, fn) fn() end },
    json = { decode = function() return payload end },
    window = {
        allWindows = function() return windows end,
        frontmostWindow = function() return front end,
        get = function(id)
            for _, w in ipairs(windows) do if w:id() == id then return w end end
        end,
    },
    alert = { show = function(message) alerts[#alerts + 1] = message end },
    task = { new = function(command, callback, args)
        assert(command == "/usr/bin/open")
        return { start = function()
            opened[#opened + 1] = args
            callback(0)
            return true
        end }
    end },
    hotkey = { bind = function(mods, key, fn)
        bindings[table.concat(mods, "+") .. "+" .. key] = fn
        return {}
    end },
    notify = {
        register = function(tag, fn) callbacks[tag] = fn end,
        deliveredNotifications = function()
            local result = {}
            for _, n in pairs(delivered) do result[#result + 1] = n end
            return result
        end,
        new = function(tag, attributes)
            assert(attributes.autoWithdraw == false and attributes.withdrawAfter == 0)
            local object = {
                getFunctionTag = function() return tag end,
                withdraw = function() delivered[tag] = nil end,
                send = function(self) delivered[tag] = self end,
            }
            return object
        end,
    },
}
local env = setmetatable({ hs = fake, io = { open = function()
    return { read = function() return "{}" end, close = function() end }
end } }, { __index = _G })
local function loadBridge() return assert(loadfile(source, "t", env))() end
local bridge = loadBridge()
local a, b, c = string.rep("a", 32), string.rep("b", 32), string.rep("c", 32)
local ghostty = { bundle = "com.mitchellh.ghostty", pid = 10 }
local function send(id, options)
    payload = options or {}
    payload.id, payload.title = id, "Agent · example"
    bridge.send("fixture")
    now = now + 3
end
delivered.buddy = { getFunctionTag = function() return "buddy-check-in" end,
    withdraw = function() error("must not dismiss Buddy") end }
bridge.bind()
assert(bindings["alt+n"] and bindings["alt+shift+n"])
send(a)
send(b)
bindings["alt+n"]()
assert(not saved.pending[b] and saved.pending[a] and delivered.buddy)
assert(not focused, "dismiss must not focus a window")

-- Repeated completions replace the session's earlier notification.
send(a)
assert(#saved.order == 1)
send(b)
delivered["agent-notify:" .. b] = nil -- dismissed manually
bindings["alt+n"]()
assert(#saved.order == 0, "skip notifications already dismissed with the mouse")

-- Capture at prompt time, then focus the captured window, not the foreground one.
windows = { window(1, "Claude", 10, ghostty.bundle), window(2, "Other", 10, ghostty.bundle) }
front = windows[1]
payload = { id = a, terminal = ghostty }
bridge.capture("fixture")
front = windows[2]
send(a, { agent = "claude", terminal = ghostty })
bindings["alt+shift+n"]()
assert(focused == 1 and not saved.pending[a])

-- A closed window must not redirect to another terminal or consume the item.
send(a, { agent = "claude", terminal = ghostty })
windows = { windows[2] }
bridge.openLatest()
assert(saved.pending[a] and #alerts == 1)
bridge.dismissLatest()

-- Codex CLI title resolves the correct window without a prompt hook.
windows = { window(3, "⠙ Respond to greeting | user", 10, ghostty.bundle), windows[1] }
send(b, { agent = "codex", terminal = ghostty, sessionTitle = "Respond to greeting", threadID = "abc-123" })
bridge.openLatest()
assert(focused == 3 and not saved.pending[b] and #opened == 0)

-- Desktop Codex opens a precise chat; clicks survive module reloads.
send(c, { agent = "codex", threadID = "abc-123" })
bridge = loadBridge()
callbacks["agent-notify:" .. c]()
assert(opened[1][3] == "codex://threads/abc-123" and not saved.pending[c])

-- Duplicate titles must not focus a random window.
windows[2] = window(4, "Respond to greeting | user", 10, ghostty.bundle)
send(b, { agent = "codex", terminal = ghostty, sessionTitle = "Respond to greeting" })
bridge.openLatest()
assert(saved.pending[b] and #alerts == 2)

-- T3 wins over terminal captures and provider links, including after reload.
for _, agent in ipairs({ "codex", "claude" }) do
    send(a, { agent = agent, terminal = ghostty, threadID = "abc-123",
        t3 = { url = "t3code://threads/def-456/abc-789", desktopPID = 42 } })
    bridge = loadBridge()
    bridge.openLatest()
    assert(opened[#opened][1] == "t3code://threads/def-456/abc-789")
    assert(not saved.pending[a] and activatedPID == 42)
end
activationOK = false
send(a, { t3 = { url = "t3code://threads/def-456/abc-789", desktopPID = 42 } })
bridge.openLatest()
assert(saved.pending[a], "failed focus must retain notification")
bridge.dismissLatest()
activationOK = true
-- Missing/invalid T3 links must never route to the provider app.
for _, t3 in ipairs({ {}, { url = "t3code://threads/invalid/path?inject" } }) do
    local count = #opened
    send(a, { agent = "codex", threadID = "abc-123", t3 = t3 })
    bridge.openLatest()
    assert(#opened == count and saved.pending[a])
    bridge.dismissLatest()
end

-- Foundation decoding may alias equal empty collections after a reload.
local shared = {}
saved = { order = shared, pending = shared, origins = shared }
bridge = loadBridge()
send(a)
assert(saved.order ~= saved.pending and saved.pending ~= saved.origins)
assert(#saved.order == 1 and saved.order[1] == a and saved.pending[a])
assert(next(saved.origins) == nil)
bridge = loadBridge()
bridge.dismissLatest()
assert(#saved.order == 0 and not saved.pending[a])

-- Repair a mixed legacy table, preserving valid records and rebuilding order.
shared = {
    [a] = { id = a, title = "Retained notification", sentAt = 50 },
    [b] = { id = 1, kind = "window", pid = 10, bundle = ghostty.bundle },
    junk = { title = "Invalid record" },
}
saved = { order = shared, pending = shared, origins = shared }
bridge = loadBridge()
assert(#saved.order == 1 and saved.order[1] == a and saved.pending[a])
assert(saved.origins[b] and not saved.origins[a] and not saved.pending[b])
assert(not saved.pending.junk)
send(c)
assert(#saved.order == 2 and saved.pending[a] and saved.pending[c])

-- Equal nested records must not retain shared references either.
shared = { kind = "window", id = 1, pid = 10, bundle = ghostty.bundle }
saved = { order = {a}, pending = {
    [a] = { id = a, title = "Retained notification", sentAt = 50, target = shared },
}, origins = { [a] = shared, [b] = shared } }
bridge = loadBridge()
assert(saved.pending[a].target ~= saved.origins[a])
assert(saved.origins[a] ~= saved.origins[b])
print("PASS: shortcuts, queue order, deduplication, manual dismissal, captured focus, closed/ambiguous windows, deep links, reload, unrelated notifications, aliased state repair")

-- OmniWM focus verification must override a successful navigate exit code.
local originalTask, originalDecode = fake.task.new, fake.json.decode
local reportedPID = 42
fake.fs.attributes = function() return {} end
fake.json.decode = function(value)
    if type(value) == "table" then return value end
    return payload
end
fake.task.new = function(command, callback, args)
    if command == "/usr/bin/open" then return originalTask(command, callback, args) end
    return { start = function()
        local result = {}
        if args[2] == "windows" then
            result.windows = {{id = "t3-window", pid = 42}}
        elseif args[2] == "focused-window" then
            result.window = {id = reportedPID == 42 and "t3-window" or "other-window"}
        else
            assert(args[2] == "navigate" and args[3] == "t3-window")
        end
        callback(0, {ok = true, result = {payload = result}})
        return true
    end }
end
for _, pid in ipairs({10, 42}) do
    reportedPID = pid
    send(a, {t3 = {url = "t3code://threads/def-456/abc-789", desktopPID = 42}})
    bridge.openLatest()
    assert((saved.pending[a] == nil) == (pid == 42),
        "dismiss only when the requested window actually has focus")
end
print("PASS: OmniWM verified focus and false-success retention")
