"""Backup document of the editor: the same layout as "python3 -m zmkmon backup". Pure except write().

The three data parts are the daemon JSON as the editor received it, so the file has the same
shape as the CLI backup. The editor does not get the serial number, so "device" has no
serialNumber.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


def document(
    *,
    timestamp: str,
    device_name: str | None,
    device_address: str | None,
    locked: bool | None,
    unsaved: bool,
    physical_layouts: Mapping[str, Any],
    keymap: Mapping[str, Any],
    behaviors: Mapping[str, Any],
    combos: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "timestamp": timestamp,
        "device": {"name": device_name, "address": device_address},
        "lockState": _lock_name(locked),
        "unsavedChanges": unsaved,
        "physicalLayouts": dict(physical_layouts),
        "keymap": dict(keymap),
        "behaviors": dict(behaviors),
        "combos": dict(combos),
    }


def write(path: str | Path, data: Mapping[str, Any]) -> None:
    """Write the document as JSON, in the same format as the CLI backup."""
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _lock_name(locked: bool | None) -> str | None:
    if locked is None:
        return None
    return "LOCKED" if locked else "UNLOCKED"
