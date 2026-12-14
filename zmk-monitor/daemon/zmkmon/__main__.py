"""Command line for zmkmond.

  python3 -m zmkmon            run the D-Bus service (same as "serve"); --no-kwin skips the KWin focus script
  python3 -m zmkmon dump      print a JSON summary of the keyboard, then exit
  python3 -m zmkmon backup P   write a full JSON backup to path P, then exit
  python3 -m zmkmon export-keymap --backup B --repo-keymap K [--out P]
                              write the live keymap as ZMK keymap text, from a backup file

dump and backup only send read requests to the keyboard. They refuse to run while the
service runs: the keyboard link takes one Studio client at a time. export-keymap reads two files only.
"""

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from concurrent.futures import Future
from pathlib import Path
from typing import Any

import dbus
import dbus.mainloop.glib
from gi.repository import GLib

from . import keymap_export, views
from .bluez import BlueZMonitor
from .service import BUS_NAME, GLibScheduler, run_service
from .session import DeviceManager, Snapshot

log = logging.getLogger("zmkmon")


class ServiceOwnsLink(RuntimeError):
    """The running service is the keyboard's Studio client; a second client mixes up the answers."""


def service_is_running() -> bool:
    return bool(dbus.SessionBus().name_has_owner(BUS_NAME))


def snapshot_keyboard(timeout: float) -> Snapshot:
    """Connect, wait for the setup, load all data, return. Raises on timeout or error."""
    if service_is_running():
        raise ServiceOwnsLink(
            f"{BUS_NAME} is running and owns the keyboard link. Use the editor's Backup button, "
            "or stop the service first: systemctl --user stop zmk-monitor"
        )
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    system_bus = dbus.SystemBus()
    loop = GLib.MainLoop()
    scheduler = GLibScheduler()
    outcome: dict[str, Any] = {}
    started = False

    def deliver(done: Future[Snapshot]) -> None:
        if done.cancelled():
            outcome["error"] = RuntimeError("snapshot was cancelled")
        elif done.exception() is not None:
            outcome["error"] = done.exception()
        else:
            outcome["snapshot"] = done.result()
        loop.quit()

    def on_change() -> None:
        nonlocal started
        session = devices.session
        if started or session is None or not session.ready:
            return
        started = True
        session.snapshot().add_done_callback(deliver)

    def give_up() -> None:
        outcome.setdefault("error", TimeoutError(f"keyboard was not ready after {timeout:g} s"))
        loop.quit()

    devices = DeviceManager(scheduler, on_change=on_change)
    monitor = BlueZMonitor(system_bus, devices)
    scheduler.call_later(timeout, give_up)
    monitor.start()
    loop.run()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["snapshot"]


def export_keymap_command(backup_path: str, repo_path: str, out_path: str | None) -> int:
    """Write the repo keymap with the live bindings. Reads the backup and the repo file only."""
    backup = keymap_export.load_backup(backup_path)
    repo_text = Path(repo_path).read_text(encoding="utf-8")
    text = keymap_export.export_keymap(backup, repo_text)
    if out_path is None:
        sys.stdout.write(text)
    else:
        Path(out_path).write_text(text, encoding="utf-8")
        print(f"wrote {out_path}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zmkmon", description="ZMK keyboard monitor daemon")
    parser.add_argument("--no-kwin", action="store_true", help="serve without loading the KWin focus script")
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="run the D-Bus service (default)")
    serve.add_argument("--no-kwin", action="store_true", default=argparse.SUPPRESS, help="serve without loading the KWin focus script")
    dump = commands.add_parser("dump", help="print a JSON summary of the keyboard, then exit")
    backup = commands.add_parser("backup", help="write a full JSON backup, then exit")
    backup.add_argument("path", help="output file")
    export = commands.add_parser("export-keymap", help="write the live keymap as ZMK keymap text, then exit")
    export.add_argument("--backup", required=True, help="backup JSON from the backup command")
    export.add_argument("--repo-keymap", required=True, help="the repo keymap file (read only)")
    export.add_argument("--out", help="write to this file instead of stdout")
    for sub in (dump, backup):
        sub.add_argument("--timeout", type=float, default=60.0, help="seconds to wait for the keyboard")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr
    )
    command = args.command or "serve"
    try:
        if command == "serve":
            return run_service(use_kwin=not args.no_kwin)
        if command == "export-keymap":
            return export_keymap_command(args.backup, args.repo_keymap, args.out)
        snapshot = snapshot_keyboard(args.timeout)
        if command == "dump":
            print(json.dumps(views.dump_summary(snapshot), indent=2))
            return 0
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        views.write_backup(args.path, views.backup_document(snapshot, stamp))
        print(f"wrote {args.path}")
        return 0
    except Exception as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
