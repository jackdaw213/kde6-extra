#!/usr/bin/env python3
"""ZMK keymap editor (zmk-monitor). The daemon starts it with OpenEditor, or run it by hand.

The editor talks only to the daemon, on the session bus (org.kde.zmkmonitor). It never opens
the keyboard.

  python3 zmk_editor.py           open the editor window
  python3 zmk_editor.py --probe   read the data once, print a JSON summary, exit (no window)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

ZMK_MONITOR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ZMK_MONITOR / "daemon"))  # zmkmon.hid: the HID key names
sys.path.insert(0, str(Path(__file__).resolve().parent))  # zmkeditor

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from PySide6.QtGui import QGuiApplication

    from zmkeditor.backend import EditorBackend


def probe_summary(backend: EditorBackend) -> dict[str, object]:
    """What the probe prints: enough to see that the daemon data was read."""
    return {
        "status": backend.status,
        "statusText": backend.statusText,
        "deviceName": backend.deviceName,
        "connected": backend.connected,
        "unsaved": backend.unsaved,
        "layers": [layer["name"] for layer in backend.layers],
        "keyCount": backend.keyCount,
        "firstKeys": [label["text"] for label in backend.keyLabels[:4]],
        "combos": {"supported": backend.combosSupported, "count": len(backend.combos)},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ZMK keymap editor")
    parser.add_argument("--probe", action="store_true", help="read the data, print a summary, exit")
    parser.add_argument("--timeout", type=float, default=20.0, help="probe: seconds to wait for the data")
    args = parser.parse_args(argv)

    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine

    from zmkeditor.app import load_window
    from zmkeditor.backend import EditorBackend
    from zmkeditor.dbus_bus import DaemonBus

    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("ZMK keymap editor")
    bus = DaemonBus()
    bus.start_signals()
    app.aboutToQuit.connect(bus.close)
    backend = EditorBackend(bus)
    engine = QQmlEngine()
    try:
        window = load_window(engine, backend)
    except RuntimeError as exc:
        print(f"zmk_editor: the window did not load: {exc}", file=sys.stderr)
        return 1

    if args.probe:
        return _probe(app, backend, window, args.timeout)
    backend.reload()
    return app.exec()


def _probe(app: QGuiApplication, backend: EditorBackend, window: QObject, timeout: float) -> int:
    """Print the summary when the first read has ended. Fail at the timeout. Shows no window."""
    from PySide6.QtCore import QTimer

    window.setProperty("visible", False)
    result: dict[str, int] = {}  # filled once: the exit code

    def finish(value: int) -> None:
        if not result:
            result["value"] = value
            app.quit()

    def on_state() -> None:
        if backend.status == "loading" or result:
            return
        print(json.dumps(probe_summary(backend), indent=2, ensure_ascii=False))
        finish(0 if backend.status == "ready" else 1)

    def give_up() -> None:
        if not result:
            print("zmk_editor: no answer from the daemon", file=sys.stderr)
            finish(1)

    backend.stateChanged.connect(on_state)
    QTimer.singleShot(int(timeout * 1000), give_up)
    backend.reload()
    app.exec()
    return result.get("value", 1)


if __name__ == "__main__":
    sys.exit(main())
