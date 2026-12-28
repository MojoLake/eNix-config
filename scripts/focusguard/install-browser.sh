#!/bin/bash
# Can repair browser setup without rebuilding or restarting the FocusGuard daemon.
set -euo pipefail
if [ "$EUID" -eq 0 ]; then
  echo 'Run this script as your normal user; it requests sudo only for system registration.' >&2
  exit 1
fi
source_dir=$(cd "$(dirname "$0")" && pwd)
policy=${1:-/Library/Application Support/FocusGuard/policy.json}
python=${2:-/usr/bin/python3}
service_dir='/Library/Application Support/FocusGuard'
staging_dir="$HOME/Library/Application Support/FocusGuard"
registration_dir='/Library/Google/Chrome/NativeMessagingHosts'

if [ ! -x "$service_dir/focusguard" ] || [ ! -f "$service_dir/browser-state.json" ]; then
  echo 'Install the updated FocusGuard service before configuring Chrome.' >&2
  exit 1
fi
"$python" "$source_dir/install-browser.py" "$source_dir" "$policy"
echo 'Registering the read-only Chrome connection in its system-wide location…'
/usr/bin/sudo /usr/bin/install -d -o root -g wheel -m 755 "$registration_dir"
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 755 "$staging_dir/chrome-bridge" "$service_dir/chrome-bridge"
/usr/bin/sudo /usr/bin/install -o root -g wheel -m 644 "$staging_dir/local.focusguard.browser.json" "$registration_dir/local.focusguard.browser.json"
echo 'Chrome connection installed. The FocusGuard service and active breaks were not restarted.'
echo 'Open chrome://extensions, enable Developer mode, and choose Load unpacked:'
echo "$staging_dir/ChromeExtension"
echo 'If already loaded, click Reload on FocusGuard instead.'
