# Slack gate

A Hammerspoon module that stops reflexively opening the Slack app during focus time.

- Breaks are `hh:00–hh:04` and `hh:30–hh:34` local time; Slack opens normally then.
- During focus time, a new Slack session may start only when its Dock badge shows a
  number (a DM or mention, including clicking such a notification). A dot (unread
  channels only) or no badge means Slack is hidden, the previous app is brought
  back, and an alert says when the next break starts.
- Slack in the browser is intentionally not gated: it is the emergency route.
- The badge comes from `lsappinfo info -long -app com.tinyspeck.slackmacgap`
  (`"StatusLabel"={ "label"="1" }`). If that output ever changes, the gate fails
  closed during focus time; use the browser and check the command's output.
- Once allowed, Slack stays accessible when you switch apps, even after its badge clears
  or the break ends. Hiding Slack (Cmd-H), closing its last standard window, or
  quitting ends the session; opening it again requires a break or a numbered badge.

Code: `scripts/slack-gate/slack_gate.lua`, loaded from `dotfiles/hammerspoon/init.lua`.
Because `init.lua` is linked to this checkout, changes apply on Hammerspoon reload;
no Home Manager rebuild is needed. To disable, remove the `slackGate` line and reload.

## Verification

```sh
"$HOME/Applications/Home Manager Apps/Hammerspoon.app/Contents/Frameworks/hs/hs" \
  -c 'dofile(os.getenv("HOME") .. "/eNix-config/scripts/slack-gate/test_slack_gate.lua")'
```

Live check: during focus time with no red number, switch to Slack; it should hide.
