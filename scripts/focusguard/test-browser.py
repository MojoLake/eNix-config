"""Installer and actual Swift native-messaging protocol tests; temporary files only."""
import importlib.util
import json
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile

source = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("installer", source / "install-browser.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def receive(process):
    assert select.select([process.stdout], [], [], 5)[0], "native host timed out"
    size = struct.unpack("@I", process.stdout.read(4))[0]
    assert 0 < size < 1024 * 1024
    return json.loads(process.stdout.read(size))


with tempfile.TemporaryDirectory() as temp:
    temp = Path(temp)
    policy = temp / "policy.json"
    policy.write_text(json.dumps({"sites": {"x": ["x.com"]}}))
    # A non-directory sentinel makes any attempt to register in Chrome's user
    # profile fail, reproducing the need for a profile-independent installer.
    chrome_profile = temp / "Library/Application Support/Google/Chrome"
    chrome_profile.parent.mkdir(parents=True)
    chrome_profile.write_text("Protected Chrome profile: do not access")
    target, extension_id = installer.prepare(source, policy, temp)
    manifest = json.loads((target / "manifest.json").read_text())
    assert manifest["host_permissions"] == ["*://x.com./*", "*://x.com/*"]
    assert len(extension_id) == 32 and set(extension_id) <= set("abcdefghijklmnop")
    assert "tabs" not in manifest["permissions"]
    assert installer.prepare(source, policy, temp)[1] == extension_id
    registration = json.loads((target.parent / "local.focusguard.browser.json").read_text())
    assert registration["allowed_origins"] == [f"chrome-extension://{extension_id}/"]
    assert registration["path"] == "/Library/Application Support/FocusGuard/chrome-bridge"
    assert (target.parent / "chrome-bridge").stat().st_mode & 0o111
    assert chrome_profile.read_text() == "Protected Chrome profile: do not access"
    snapshot = temp / "browser-state.json"
    process = subprocess.Popen([sys.argv[1], "--bridge", str(snapshot)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert receive(process)["unavailable"] is True
        payload = {"version": 1, "enabled": True, "generatedAt": 100, "sites": {"x": ["x.com"]}, "expires": {"x": 160}}
        snapshot.write_text(json.dumps(payload))
        assert receive(process) == payload
        snapshot.write_text("corrupt")
        assert receive(process)["unavailable"] is True
        process.stdout.close()
        assert process.wait(timeout=5) != 0, "bridge exits when Chrome closes its pipe"
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
print("PASS: browser installer and Swift native-messaging framing/lifecycle")
