"""Tests for pomodoro_work_bridge.py (native-messaging host) and install.sh.

Run from this directory: python3 -m unittest -v test_bridge.py
"""

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST = HERE / "pomodoro_work_bridge.py"
INSTALL = HERE / "install.sh"

EMPTY = {"dayKey": None, "workedMinutes": 0, "updatedAt": 0}
UNSUPPORTED = {"error": "unsupported"}
VALID = {"dayKey": "2026-12-07", "workedMinutes": 312.5, "updatedAt": 1765100000000}


def frame(message):
    """Frame a dict (JSON-encoded) or raw bytes as a native message."""
    body = message if isinstance(message, bytes) else json.dumps(message).encode("utf-8")
    return struct.pack("<I", len(body)) + body


def unframe(raw):
    """Decode exactly one framed reply, asserting the framing is consistent."""
    if len(raw) < 4:
        raise AssertionError(f"reply shorter than header: {raw!r}")
    (length,) = struct.unpack("<I", raw[:4])
    if len(raw) != 4 + length:
        raise AssertionError(f"reply length mismatch: header={length}, got {len(raw) - 4}")
    return json.loads(raw[4:].decode("utf-8"))


class HostTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.state = self.tmp / "work-today.json"

    def env(self, **overrides):
        """Copy of the environment with state-path variables cleared, then overridden."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("POMODORO_WORK_STATE", "XDG_STATE_HOME")}
        env.update(overrides)
        return env

    def run_host(self, stdin, env=None):
        if env is None:
            env = self.env(POMODORO_WORK_STATE=str(self.state))
        return subprocess.run(
            [sys.executable, str(HOST)],
            input=stdin, capture_output=True, env=env, timeout=10,
        )

    def ask(self, message, env=None):
        proc = self.run_host(frame(message), env)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        return unframe(proc.stdout)

    def write_state(self, text):
        self.state.write_text(text, encoding="utf-8")

    def test_valid_file_is_returned(self):
        self.write_state(json.dumps({**VALID, "extra": "ignored"}))
        self.assertEqual(self.ask({"type": "workToday"}), VALID)

    def test_zero_values_and_integer_minutes_are_valid(self):
        self.write_state(json.dumps({"dayKey": "2026-01-01", "workedMinutes": 0, "updatedAt": 0}))
        self.assertEqual(
            self.ask({"type": "workToday"}),
            {"dayKey": "2026-01-01", "workedMinutes": 0, "updatedAt": 0},
        )

    def test_missing_file_gives_null_reply(self):
        self.assertFalse(self.state.exists())
        self.assertEqual(self.ask({"type": "workToday"}), EMPTY)

    def test_corrupt_json_gives_null_reply(self):
        self.write_state('{"dayKey": "2026-12-07", "workedMinutes": ')
        self.assertEqual(self.ask({"type": "workToday"}), EMPTY)

    def test_non_object_json_gives_null_reply(self):
        self.write_state("[1, 2, 3]")
        self.assertEqual(self.ask({"type": "workToday"}), EMPTY)

    def test_nan_minutes_gives_null_reply(self):
        self.write_state('{"dayKey": "2026-12-07", "workedMinutes": NaN, "updatedAt": 1}')
        self.assertEqual(self.ask({"type": "workToday"}), EMPTY)

    def test_invalid_fields_give_null_reply(self):
        cases = {
            "negative minutes": {**VALID, "workedMinutes": -1},
            "string minutes": {**VALID, "workedMinutes": "312"},
            "bool minutes": {**VALID, "workedMinutes": True},
            "null minutes": {**VALID, "workedMinutes": None},
            "bad dayKey format": {**VALID, "dayKey": "2026-1-7"},
            "dayKey with trailing newline": {**VALID, "dayKey": "2026-12-07\n"},
            "numeric dayKey": {**VALID, "dayKey": 20261207},
            "bool updatedAt": {**VALID, "updatedAt": False},
            "negative updatedAt": {**VALID, "updatedAt": -5},
            "missing dayKey": {k: v for k, v in VALID.items() if k != "dayKey"},
        }
        for label, content in cases.items():
            with self.subTest(label):
                self.write_state(json.dumps(content))
                self.assertEqual(self.ask({"type": "workToday"}), EMPTY)

    def test_unknown_type_gives_error_reply(self):
        self.write_state(json.dumps(VALID))
        self.assertEqual(self.ask({"type": "somethingElse"}), UNSUPPORTED)

    def test_malformed_request_gives_error_reply(self):
        for label, body in {
            "not JSON": b"{not json",
            "invalid UTF-8": b"\xff\xfe\x00",
            "JSON array": b'["workToday"]',
            "type not a string": b'{"type": 5}',
            "empty body": b"",
        }.items():
            with self.subTest(label):
                self.assertEqual(unframe(self.run_host(frame(body)).stdout), UNSUPPORTED)

    def test_oversized_request_is_rejected_without_reading_body(self):
        header = struct.pack("<I", 1024 * 1024 + 1)
        proc = self.run_host(header)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        self.assertEqual(unframe(proc.stdout), UNSUPPORTED)

    def test_empty_stdin_gives_no_output(self):
        for label, stdin in {"no bytes": b"", "partial header": b"\x05\x00"}.items():
            with self.subTest(label):
                proc = self.run_host(stdin)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, b"")

    def test_default_path_uses_xdg_state_home(self):
        xdg = self.tmp / "xdg-state"
        (xdg / "pomodoro").mkdir(parents=True)
        (xdg / "pomodoro" / "work-today.json").write_text(json.dumps(VALID))
        self.assertEqual(self.ask({"type": "workToday"}, self.env(XDG_STATE_HOME=str(xdg))), VALID)

    def test_default_path_uses_home_local_state(self):
        home = self.tmp / "home"
        (home / ".local" / "state" / "pomodoro").mkdir(parents=True)
        (home / ".local" / "state" / "pomodoro" / "work-today.json").write_text(json.dumps(VALID))
        self.assertEqual(self.ask({"type": "workToday"}, self.env(HOME=str(home))), VALID)


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()

    def run_install(self):
        env = {**os.environ, "HOME": str(self.home)}
        return subprocess.run(["bash", str(INSTALL)], env=env,
                              capture_output=True, text=True, timeout=30)

    def manifest_paths(self):
        name = "pomodoro_work_bridge.json"
        return [self.home / ".mozilla" / "native-messaging-hosts" / name,
                self.home / ".zen" / "native-messaging-hosts" / name]

    def test_install_writes_manifests_and_is_idempotent(self):
        first = self.run_install()
        self.assertEqual(first.returncode, 0, first.stderr)
        installed = self.home / ".local" / "share" / "pomodoro" / "pomodoro_work_bridge.py"
        self.assertTrue(installed.is_file())
        self.assertTrue(os.access(installed, os.X_OK))
        self.assertEqual(installed.read_bytes(), HOST.read_bytes())

        for manifest in self.manifest_paths():
            data = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(data["name"], "pomodoro_work_bridge")
            self.assertEqual(data["path"], str(installed))
            self.assertTrue(Path(data["path"]).is_absolute())
            self.assertEqual(data["type"], "stdio")
            self.assertEqual(data["allowed_extensions"], ["screentime-manager@local.fork"])
        snapshot = [p.read_bytes() for p in self.manifest_paths()] + [installed.read_bytes()]

        second = self.run_install()
        self.assertEqual(second.returncode, 0, second.stderr)
        again = [p.read_bytes() for p in self.manifest_paths()] + [installed.read_bytes()]
        self.assertEqual(snapshot, again)

        state = self.home / "state.json"
        state.write_text(json.dumps(VALID))
        proc = subprocess.run(
            [sys.executable, str(installed)], input=frame({"type": "workToday"}),
            capture_output=True, env={**os.environ, "POMODORO_WORK_STATE": str(state)},
            timeout=10,
        )
        self.assertEqual(unframe(proc.stdout), VALID)

    def test_install_handles_special_characters_in_home(self):
        self.home = Path(self.home.parent) / 'home "quoted" \\ back'
        self.home.mkdir()
        proc = self.run_install()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for manifest in self.manifest_paths():
            data = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(
                data["path"],
                str(self.home / ".local" / "share" / "pomodoro" / "pomodoro_work_bridge.py"),
            )


if __name__ == "__main__":
    unittest.main()
