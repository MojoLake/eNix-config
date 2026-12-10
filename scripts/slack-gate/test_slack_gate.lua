-- Run with hs -c 'dofile(".../test_slack_gate.lua")'. All effects are mocked.
local path = debug.getinfo(1, "S").source:sub(2):match("(.*/)") .. "slack_gate.lua"
local callback, minute, badge, alerts = nil, 12, nil, {}
local slack, editor

local function fakeApp(bundle)
    local app = { hidden = 0, activated = 0, running = true }
    function app:bundleID() return bundle end
    function app:hide() self.hidden = self.hidden + 1 end
    function app:activate() self.activated = self.activated + 1 end
    function app:isRunning() return self.running end
    return app
end

local fake = {
    application = { watcher = {
        activated = "activated", deactivated = "deactivated",
        new = function(fn)
            callback = fn
            return { start = function() end }
        end,
    } },
    execute = function(command)
        assert(command == "/usr/bin/lsappinfo info -long -app com.tinyspeck.slackmacgap")
        return badge
    end,
    alert = { show = function(message) alerts[#alerts + 1] = message end },
}
local env = setmetatable({ hs = fake, os = { date = function(format)
    assert(format == "*t")
    return { min = minute }
end } }, { __index = _G })
local gate = assert(loadfile(path, "t", env))().start()

local function info(label)
    return '"LSDisplayName"="Slack"\n    "StatusLabel"={ "label"="' .. label .. '" }\n'
end

-- Break boundaries.
for _, case in ipairs({ { 0, true }, { 4, true }, { 5, false }, { 29, false },
    { 30, true }, { 34, true }, { 35, false }, { 59, false } }) do
    assert(gate.isBreak(case[1]) == case[2], "isBreak(" .. case[1] .. ")")
end

-- Badge parsing: digits allow; a dot, empty label, missing badge or output do not.
assert(gate.badgeAllows(info("1")) and gate.badgeAllows(info("12")))
assert(not gate.badgeAllows(info("•")) and not gate.badgeAllows(info("")))
assert(not gate.badgeAllows('"LSDisplayName"="Slack"\n') and not gate.badgeAllows(nil))

slack, editor = fakeApp("com.tinyspeck.slackmacgap"), fakeApp("com.mitchellh.ghostty")
callback("Ghostty", "activated", editor)

-- Focus time without a mention: hide Slack and return to the previous app.
badge = info("•")
callback("Slack", "activated", slack)
assert(slack.hidden == 1 and editor.activated == 1, "focus time should block Slack")
assert(alerts[1] == "Focus time: Slack opens at :30 (18 min)", alerts[1])

-- The next break after the half hour is on the hour.
minute = 47
callback("Slack", "activated", slack)
assert(alerts[2] == "Focus time: Slack opens at :00 (13 min)", alerts[2])

-- A mention badge allows Slack during focus time.
badge = info("2")
callback("Slack", "activated", slack)
assert(slack.hidden == 2 and #alerts == 2, "a mention should allow Slack")

-- Breaks allow Slack without reading the badge.
badge, minute = nil, 31
fake.execute = function() error("badge should not be read during a break") end
callback("Slack", "activated", slack)
assert(slack.hidden == 2, "breaks should allow Slack")

-- Other events and apps are ignored; a quit previous app is not reactivated.
minute, fake.execute = 10, function() return nil end
callback("Slack", "deactivated", slack)
assert(slack.hidden == 2)
editor.running = false
callback("Slack", "activated", slack)
assert(slack.hidden == 3 and editor.activated == 2, "quit apps must not be activated")

print("PASS: Slack gate break times, badge parsing, blocking and allowing")
