"""Persistent settings of zmkmond.

The file is $XDG_CONFIG_HOME/zmk-monitor/config.json (default: ~/.config/zmk-monitor/config.json).
A missing or broken file gives the defaults. A wrong value gives the default of that key only.
save() writes a temp file in the same folder and renames it, so a crash never leaves half a file.
"""

import contextlib
import json
import logging
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .messages import Layer

log = logging.getLogger(__name__)

DIR_NAME = "zmk-monitor"
FILE_NAME = "config.json"
GAME_LAYER_NAME = "adjust"
MAX_LAYER_ID = 0xFFFF_FFFF


@dataclass(frozen=True)
class Settings:
    auto_game_enabled: bool = True
    # None: not chosen. The effective game layer then follows the default (see effective_game_layer).
    game_layer_id: int | None = None


def config_path(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    base = env.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):
        base = str(Path.home() / ".config")
    return Path(base) / DIR_NAME / FILE_NAME


def default_game_layer_id(layers: Sequence[Layer]) -> int | None:
    """The id of the layer named "adjust", or None when there is no such layer."""
    for layer in layers:
        if layer.name == GAME_LAYER_NAME:
            return layer.id
    return None


def effective_game_layer(settings: Settings, layers: Sequence[Layer]) -> int | None:
    if settings.game_layer_id is not None:
        return settings.game_layer_id
    return default_game_layer_id(layers)


def unknown_game_layer(layer_id: int, layers: Sequence[Layer] | None) -> bool:
    """True when the keymap is known and has no layer with this id. An unknown keymap is never unknown."""
    return layers is not None and all(layer.id != layer_id for layer in layers)


def load(path: Path) -> Settings:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Settings()
    except (OSError, UnicodeDecodeError) as exc:
        log.warning("cannot read %s, using the defaults: %s", path, exc)
        return Settings()
    try:
        data = json.loads(text)
    except ValueError as exc:
        log.warning("%s is not valid JSON, using the defaults: %s", path, exc)
        return Settings()
    if not isinstance(data, dict):
        log.warning("%s must hold a JSON object, using the defaults", path)
        return Settings()
    return Settings(
        auto_game_enabled=_flag(path, data, "autoGameEnabled", default=True),
        game_layer_id=_layer_id(path, data, "gameLayerId"),
    )


def save(path: Path, settings: Settings) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(to_json(settings), indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".config.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def to_json(settings: Settings) -> dict[str, Any]:
    return {"autoGameEnabled": settings.auto_game_enabled, "gameLayerId": settings.game_layer_id}


def _flag(path: Path, data: Mapping[str, Any], key: str, *, default: bool) -> bool:
    value = data.get(key, default)
    if isinstance(value, bool):
        return value
    log.warning("%s: %s must be true or false; using %s", path, key, default)
    return default


def _layer_id(path: Path, data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_LAYER_ID:
        return value
    log.warning("%s: %s must be a layer id or null; using null", path, key)
    return None
