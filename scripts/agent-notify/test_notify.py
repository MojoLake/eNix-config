import importlib.util
import io
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import tomlkit

sys.dont_write_bytecode = True


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


configure = load("configure")
notify = load("notify")


class NotificationsTest(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(notify.os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        notify.os.environ.pop("T3CODE_THREAD_ID", None)

    def test_t3_desktop_uses_outermost_electron_ancestor(self):
        result = type("Result", (), {"stdout": "10 20 /bin/codex\n20 30 /Applications/Electron.app/Contents/MacOS/Electron\n30 1 /Applications/Electron.app/Contents/MacOS/Electron\n"})()
        with patch.object(notify.os, "getppid", return_value=10), patch.object(notify.subprocess, "run", return_value=result):
            self.assertEqual(notify.t3_desktop_pid(), 30)

    def test_t3_completion_without_tool_environment(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {"T3CODE_HOME": temporary}):
            directory = Path(temporary) / "userdata"
            directory.mkdir()
            (directory / "environment-id").write_text("def-456")
            with closing(sqlite3.connect(directory / "statev2.sqlite")) as connection:
                connection.execute("CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, provider TEXT, payload_json TEXT)")
                for agent in ("codex", "claude"):
                    connection.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES (?, ?, ?)",
                        ("abc-123", "claudeAgent" if agent == "claude" else agent, json.dumps({"nativeThreadRef": {"nativeId": agent + "-session"}})))
                connection.commit()
            for agent in ("codex", "claude"):
                event = {"thread-id" if agent == "codex" else "session_id": agent + "-session"}
                self.assertEqual(notify.t3_context(agent, event)["url"], "t3code://threads/def-456/abc-123")
            self.assertIsNone(notify.t3_context("codex", {"thread-id": "standalone"}))

    def test_t3_children_are_silent_but_roots_and_forks_notify(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {
            "T3CODE_HOME": temporary, "CODEX_THREAD_ID": "",
        }):
            directory = Path(temporary) / "userdata"
            directory.mkdir()
            with closing(sqlite3.connect(directory / "statev2.sqlite")) as db, db:
                db.execute("CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, provider TEXT, payload_json TEXT)")
                db.execute("CREATE TABLE orchestration_v2_projection_threads (thread_id TEXT, payload_json TEXT)")
                for name, lineage in [("root", None),
                                      ("child", {"parentThreadId": "root", "relationshipToParent": "subagent"}),
                                      ("fork", {"parentThreadId": "root", "relationshipToParent": "fork"})]:
                    db.execute("INSERT INTO orchestration_v2_projection_threads VALUES (?, ?)",
                               (name, json.dumps({"lineage": lineage})))
                    for provider in ("claudeAgent", "codex"):
                        db.execute("INSERT INTO orchestration_v2_projection_provider_threads VALUES (?, ?, ?)",
                                   (name, provider, json.dumps({"nativeThreadRef": {"nativeId": name + "-session"}})))
            for agent in ("claude", "codex"):
                for name in ("root", "child", "fork"):
                    for capture in (False, True):
                        for use_environment in (False, True):
                            with self.subTest(agent=agent, name=name, capture=capture, env=use_environment):
                                event = {"type": "agent-turn-complete",
                                         "thread-id" if agent == "codex" else "session_id": name + "-session"}
                                raw = json.dumps(event)
                                argv = ["notify.py"] + (["capture"] if capture else []) + [agent, raw]
                                with patch.dict(notify.os.environ), \
                                     patch.object(notify.sys, "argv", argv), \
                                     patch.object(notify.sys, "stdin", io.StringIO(raw)), \
                                     patch.object(notify, "codex_should_notify", return_value=True), \
                                     patch.object(notify, "forward_codex") as forward, \
                                     patch.object(notify, "terminal_context", return_value=None), \
                                     patch.object(notify, "t3_desktop_pid", return_value=None), \
                                     patch.object(notify, "send_to_hammerspoon") as send:
                                    if use_environment:
                                        notify.os.environ["T3CODE_THREAD_ID"] = name
                                        # Exercise lineage lookup without a provider session ID.
                                        event.pop("thread-id" if agent == "codex" else "session_id")
                                        raw = json.dumps(event)
                                        notify.sys.argv[-1] = raw
                                        notify.sys.stdin = io.StringIO(raw)
                                    notify.main()
                                    self.assertEqual(send.call_count, int(name != "child"))
                                    if agent == "codex" and not capture:
                                        forward.assert_called_once_with(raw)
                                    else:
                                        forward.assert_not_called()

    def test_t3_unavailable_metadata_keeps_known_delegates_silent(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {"T3CODE_HOME": temporary}):
            for thread_id, child in [("thread:delegated-task:example", True), ("root", False)]:
                with patch.dict(notify.os.environ, {"T3CODE_THREAD_ID": thread_id}):
                    self.assertEqual(bool(notify.t3_context().get("subagent")), child)

    def test_t3_link_uses_t3_thread_and_environment(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {
            "T3CODE_HOME": temporary, "T3CODE_THREAD_ID": "abc-123",
        }), patch.object(notify, "terminal_context", return_value=None):
            directory = Path(temporary) / "userdata"
            directory.mkdir()
            (directory / "environment-id").write_text("def-456\n")
            for agent in ("codex", "claude"):
                data = notify.payload(agent, {"thread-id": "provider-id"})
                self.assertEqual(data["t3"]["url"], "t3code://threads/def-456/abc-123")
            (directory / "environment-id").unlink()
            self.assertEqual(notify.t3_context(), {"threadID": "abc-123"})
            (directory / "environment-id").write_text("invalid/path")
            self.assertNotIn("url", notify.t3_context())
        notify.os.environ.pop("T3CODE_THREAD_ID", None)
        self.assertIsNone(notify.t3_context())

    def test_desktop_wrapper_cannot_forward_back_to_our_hook(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / ".codex").mkdir()
            command = str(home / ".local/bin/agent-notify")
            own = [command, "codex"]
            desktop = ["/Applications/Computer Use/SkyComputerUseClient", "turn-ended"]
            wrapped = desktop + ["--previous-notify", json.dumps(own)]
            codex = home / ".codex/config.toml"
            codex.write_text(tomlkit.dumps({"notify": wrapped}))
            configure.configure(home, command, {})
            saved = home / ".local/state/agent-notify/codex-notify.json"
            self.assertEqual(json.loads(saved.read_text()), desktop)
            self.assertEqual(tomlkit.parse(codex.read_text())["notify"], own)
            # An already-saved cycle must be repaired on the next activation.
            saved.write_text(json.dumps(wrapped))
            configure.configure(home, command, {})
            self.assertEqual(json.loads(saved.read_text()), desktop)
            unrelated = desktop + ["--previous-notify", json.dumps(["/other/hook"])]
            self.assertEqual(configure.without_self_callback(unrelated, own), unrelated)

    def test_merge_preserves_settings_callback_comments_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / ".codex").mkdir()
            (home / ".claude").mkdir()
            codex = home / ".codex/config.toml"
            original = '# Keep this comment\nnotify = ["/old helper", "turn-ended"]\nmodel = "my-model"\n'
            codex.write_text(original)
            claude = home / ".claude/settings.json"
            claude.write_text(json.dumps({"theme": "light", "hooks": {"Stop": [
                {"hooks": [{"type": "command", "command": "existing-hook"}]}]}}))
            command = str(home / ".local/bin/agent-notify")
            settings = {"projects": {str(home): {"trust_level": "trusted"}}}
            configure.configure(home, command, settings)
            first = (codex.read_text(), claude.read_text())
            configure.configure(home, command, settings)
            self.assertEqual(first, (codex.read_text(), claude.read_text()))
            parsed = tomlkit.parse(codex.read_text())
            self.assertEqual(parsed["model"], "my-model")
            self.assertEqual(parsed["notify"], [command, "codex"])
            self.assertIn("# Keep this comment", codex.read_text())
            self.assertEqual(codex.with_name("config.toml.pre-agent-notify").read_text(), original)
            saved = home / ".local/state/agent-notify/codex-notify.json"
            self.assertEqual(json.loads(saved.read_text()), ["/old helper", "turn-ended"])
            parsed = json.loads(claude.read_text())
            self.assertEqual(parsed["theme"], "light")
            self.assertEqual(len(parsed["hooks"]["Stop"]), 2)
            self.assertEqual(parsed["hooks"]["Stop"][0]["hooks"][0]["command"], "existing-hook")

    def test_current_and_older_codex_database_and_fallback(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {"CODEX_HOME": temporary}):
            path = Path(temporary) / "state_5.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE threads (id TEXT, title TEXT, name TEXT)")
                db.execute("INSERT INTO threads VALUES (?, ?, ?)", ("session", "hi", "Respond to greeting"))
            self.assertEqual(notify.codex_title("session"), "Respond to greeting")
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("ALTER TABLE threads DROP COLUMN name")
            self.assertEqual(notify.codex_title("session"), "hi")
            self.assertEqual(notify.label("codex", {"thread-id": "unknown", "cwd": "/work/project"}), "Codex · project")

    def test_claude_renamed_session(self):
        with tempfile.TemporaryDirectory() as temporary:
            transcript = Path(temporary) / "session.jsonl"
            transcript.write_text('invalid line\n' + json.dumps({"type": "custom-title", "customTitle": "Debug router"}) + "\n")
            self.assertEqual(notify.claude_title({"transcript_path": str(transcript)}), "Debug router")

    def test_claude_hooks_only_run_outside_codex(self):
        event = {"session_id": "claude-chat", "session_title": "Review router"}
        for thread_id in (None, "", "parent-codex-chat"):
            for capture in (False, True):
                with self.subTest(thread_id=thread_id, capture=capture):
                    argv = ["notify.py"] + (["capture"] if capture else []) + ["claude"]
                    with patch.dict(notify.os.environ), \
                         patch.object(notify.sys, "argv", argv), \
                         patch.object(notify.sys, "stdin", io.StringIO(json.dumps(event))), \
                         patch.object(notify, "terminal_context", return_value=None) as terminal, \
                         patch.object(notify, "send_to_hammerspoon") as send:
                        notify.os.environ.pop("CODEX_THREAD_ID", None)
                        if thread_id is not None:
                            notify.os.environ["CODEX_THREAD_ID"] = thread_id
                        notify.main()
                        if thread_id:
                            terminal.assert_not_called()
                            send.assert_not_called()
                        else:
                            send.assert_called_once()
                            self.assertEqual(send.call_args.args[0]["agent"], "claude")
                            self.assertEqual(send.call_args.kwargs, {"capture": capture})

    def test_codex_completion_filters_background_tasks_but_always_forwards(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {"CODEX_HOME": temporary}):
            path = Path(temporary) / "state_5.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE threads (id TEXT, title TEXT, source TEXT, agent_path TEXT)")
                db.executemany("INSERT INTO threads VALUES (?, ?, ?, ?)", [
                    ("chat", "User conversation", "cli", None),
                    ("untitled", "", "vscode", "/root"),
                    ("child", "Worker", json.dumps({"subagent": {"thread_spawn": {"parent_thread_id": "chat"}}}), None),
                    ("memory", "", json.dumps({"subagent": "memory_consolidation"}), None),
                    ("legacy-child", "Worker", "subagent", None),
                    ("path-child", "Worker", "cli", "/root/worker"),
                ])
            for thread_id, expected in [("chat", True), ("untitled", True),
                                        ("temporary-title-task", False), (None, False),
                                        ("child", False), ("memory", False),
                                        ("legacy-child", False), ("path-child", False)]:
                with self.subTest(thread_id=thread_id):
                    raw = json.dumps({"type": "agent-turn-complete", "thread-id": thread_id})
                    with patch.object(notify.sys, "argv", ["notify.py", "codex", raw]), \
                         patch.object(notify, "forward_codex") as forward, \
                         patch.object(notify, "terminal_context", return_value=None), \
                         patch.object(notify, "send_to_hammerspoon") as send:
                        notify.main()
                        forward.assert_called_once_with(raw)
                        self.assertEqual(send.call_count, int(expected))
                        if expected:
                            self.assertEqual(send.call_args.args[0]["threadID"], thread_id)

    def test_missing_or_unreadable_codex_metadata_skips_banner(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(notify.os.environ, {"CODEX_HOME": temporary}):
            self.assertFalse(notify.codex_should_notify("chat"))
            path = Path(temporary) / "state_5.sqlite"
            path.write_text("not a database")
            raw = '{"type":"agent-turn-complete","thread-id":"chat"}'
            with patch.object(notify.sys, "argv", ["notify.py", "codex", raw]), \
                 patch.object(notify, "forward_codex") as forward, \
                 patch.object(notify, "send_to_hammerspoon") as send:
                notify.main()
                forward.assert_called_once_with(raw)
                send.assert_not_called()

    def test_titles_are_data_not_lua_or_shell_code(self):
        malicious = 'Quotes " and $(touch /tmp/unwanted)'
        with patch.object(notify.sys, "argv", ["notify.py", "pi", json.dumps({"title": malicious})]), \
             patch.object(notify, "terminal_context", return_value=None), \
             patch.object(notify, "send_to_hammerspoon") as send:
            notify.main()
            self.assertEqual(send.call_args.args[0]["title"], "Pi · " + malicious)
            self.assertEqual(send.call_args.kwargs, {"capture": False})

    def test_bridge_uses_private_json_and_cleans_it_up(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(notify, "HOME", Path(temporary)):
            data = {"title": 'Unicode α and "quotes"', "id": "0" * 32}
            paths = []
            def run(args, **kwargs):
                path = next((Path(temporary) / ".local/state/agent-notify").glob("*.json"))
                paths.append(path)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(json.loads(path.read_text()), data)
                self.assertNotIn(data["title"], args[-1])
                self.assertNotIn("shell", kwargs)
                return type("Result", (), {"returncode": 0, "stdout": "AGENT_NOTIFY_OK", "stderr": ""})()
            with patch.object(notify.subprocess, "run", side_effect=run):
                notify.send_to_hammerspoon(data)
            self.assertFalse(paths[0].exists())

    def test_terminal_ancestor_not_inherited_environment(self):
        result = type("Result", (), {"stdout": "10 20 /bin/sh\n20 30 /bin/claude\n30 1 /Applications/Ghostty.app/Contents/MacOS/ghostty\n"})()
        with patch.object(notify.os, "getppid", return_value=10), \
             patch.object(notify.subprocess, "run", return_value=result):
            self.assertEqual(notify.terminal_context(), {"bundle": "com.mitchellh.ghostty", "pid": 30})
            result.stdout = "10 1 /Applications/ChatGPT.app/Contents/MacOS/ChatGPT\n"
            self.assertIsNone(notify.terminal_context())

    def test_capture_and_completion_have_same_session_identity(self):
        event = {"session_id": "session", "cwd": "/work/a"}
        with patch.object(notify, "terminal_context", return_value=None):
            capture = notify.payload("pi", event)
            event.update({"title": "New title", "cwd": "/work/b"})
            self.assertEqual(capture["id"], notify.payload("pi", event)["id"])

    def test_original_callback_receives_exact_event(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(notify, "HOME", Path(temporary)):
            path = Path(temporary) / ".local/state/agent-notify/codex-notify.json"
            path.parent.mkdir(parents=True)
            path.write_text('["/helper with spaces", "turn-ended"]')
            raw = '{"type":"agent-turn-complete","thread-id":"example"}'
            with patch.object(notify.subprocess, "run") as run:
                notify.forward_codex(raw)
                self.assertEqual(run.call_args.args[0], ["/helper with spaces", "turn-ended", raw])


if __name__ == "__main__":
    unittest.main()
