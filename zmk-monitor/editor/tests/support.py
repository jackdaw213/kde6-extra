"""Shared test data: the real Sofle backup from the daemon tests, and a fake daemon."""

import json
from pathlib import Path
from typing import Any

from zmkeditor import model

from . import DAEMON_DIR

FIXTURE_PATH = DAEMON_DIR / "tests" / "data" / "sofle-live-backup.json"
KEYMAP_PATH = DAEMON_DIR / "tests" / "data" / "sofle.keymap"


def load_fixture() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def load_model() -> tuple[dict[int, model.Behavior], model.Keymap, model.PhysicalLayouts]:
    data = load_fixture()
    return (
        model.parse_behaviors(data["behaviors"]),
        model.parse_keymap(data["keymap"]),
        model.parse_layouts(data["physicalLayouts"]),
    )


def fixture_path() -> Path:
    return FIXTURE_PATH
