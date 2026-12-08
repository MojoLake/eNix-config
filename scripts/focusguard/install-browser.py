#!/usr/bin/env python3
"""Prepare a stable unpacked extension and stage its system native-host registration."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys


def prepare(source, policy_path, home):
    source, home = Path(source), Path(home)
    policy = json.loads(Path(policy_path).read_text())
    sites = policy["sites"]
    support = home / "Library/Application Support"
    target = support / "FocusGuard/ChromeExtension"
    target.mkdir(parents=True, exist_ok=True)
    for path in (source / "chrome").iterdir():
        if path.is_file():
            shutil.copyfile(path, target / path.name)
    key = (source / "chrome/public-key.txt").read_text().strip()
    digest = hashlib.sha256(base64.b64decode(key, validate=True)).hexdigest()[:32]
    extension_id = "".join(chr(ord("a") + int(n, 16)) for n in digest)
    patterns = sorted({f"*://{host}{dot}/*" for domains in sites.values()
                       for host in domains for dot in ("", ".")})
    manifest = json.loads((source / "chrome/manifest.json").read_text())
    manifest.update(key=key, host_permissions=patterns,
                    content_scripts=[{"matches": patterns, "js": ["guard.js"],
                                      "run_at": "document_start"}])
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (target / "config.js").write_text("export const sites = " + json.dumps(sites, sort_keys=True) + ";\n")
    bridge = target.parent / "chrome-bridge"
    bridge.write_text('#!/bin/sh\nexec "/Library/Application Support/FocusGuard/focusguard" browser-bridge\n')
    bridge.chmod(0o755)
    # Chrome's profile can be protected by macOS App Data Protection. Stage here;
    # install-browser.sh uses Chrome's documented system-wide registration path.
    registration = target.parent / "local.focusguard.browser.json"
    registration.write_text(json.dumps({
        "name": "local.focusguard.browser",
        "description": "Read-only FocusGuard block and expiry status",
        "path": "/Library/Application Support/FocusGuard/chrome-bridge",
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{extension_id}/"],
    }, indent=2) + "\n")
    return target, extension_id


if __name__ == "__main__":
    if os.geteuid() == 0:
        sys.exit("Run browser setup as your normal user, without sudo.")
    target, extension_id = prepare(sys.argv[1], sys.argv[2], Path.home())
    print(f"Chrome extension prepared: {target}")
    print("Native-host files staged; install-browser.sh completes system registration.")
    print(f"Extension ID: {extension_id}")
