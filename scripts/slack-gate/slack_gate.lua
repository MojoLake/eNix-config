-- Slack gate: during focus time, the Slack app may come to the front only when
-- its Dock badge shows a number (a DM or mention). Breaks are hh:00-hh:04 and
-- hh:30-hh:34 local time. Slack in the browser is deliberately not gated.
local M = {}
local slackBundleID = "com.tinyspeck.slackmacgap"

function M.isBreak(minute)
    return minute % 30 < 5
end

-- `lsappinfo info -long` prints the badge as `"StatusLabel"={ "label"="3" }`.
-- A dot means unread channels only; no StatusLabel means no badge.
function M.badgeAllows(info)
    if type(info) ~= "string" then return false end
    local label = info:match('"StatusLabel"=%{%s*"label"="([^"]*)"')
    return label ~= nil and label:find("%d") ~= nil
end

local function readBadge()
    -- Takes about 10 ms; `-only StatusLabel` returns nothing on this macOS.
    return hs.execute("/usr/bin/lsappinfo info -long -app " .. slackBundleID)
end

function M.start()
    local watcher = hs.application.watcher
    local previous
    local sessionAllowed = false
    -- Include hidden/minimized windows and windows on other Spaces. Only closing
    -- the last standard window ends a session through this filter.
    local filter = hs.window.filter
    M.windows = filter.new(false):setAppFilter("Slack", { allowRoles = "AXStandardWindow" })
    M.windows:subscribe(filter.hasNoWindows, function() sessionAllowed = false end)
    M.watcher = watcher.new(function(_, event, app)
        if not app then return end
        if app:bundleID() == slackBundleID
            and (event == watcher.hidden or event == watcher.terminated) then
            sessionAllowed = false
            return
        end
        if event ~= watcher.activated then return end
        if app:bundleID() ~= slackBundleID then
            previous = app
            return
        end
        if sessionAllowed then return end
        local now = os.date("*t")
        if M.isBreak(now.min) or M.badgeAllows(readBadge()) then
            sessionAllowed = true
            return
        end
        app:hide()
        if previous and previous:isRunning() then previous:activate() end
        local wait = 30 - now.min % 30
        hs.alert.show(string.format("Focus time: Slack opens at :%02d (%d min)",
            (now.min + wait) % 60, wait))
    end)
    M.watcher:start()
    return M
end

return M
