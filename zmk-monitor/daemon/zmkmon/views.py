"""JSON shapes of the Studio data: D-Bus replies, the dump summary and the backup file.

Every function returns plain dicts and lists. Callers encode them with json.
"""

import json
from pathlib import Path
from typing import Any

from . import messages as m
from .session import Snapshot

OK_REPLY: dict[str, Any] = {"ok": True}
INT32_MIN = -(1 << 31)
INT32_MAX = (1 << 31) - 1
UINT32_MAX = (1 << 32) - 1


class BadArgument(ValueError):
    """A value from a D-Bus caller that the daemon does not accept. The message names the field."""


def keymap(km: m.Keymap) -> dict[str, Any]:
    return {
        "layers": [layer(item) for item in km.layers],
        "availableLayers": km.available_layers,
        "maxLayerNameLength": km.max_layer_name_length,
    }


def layer(item: m.Layer) -> dict[str, Any]:
    return {
        "id": item.id,
        "name": item.name,
        "bindings": [
            {"behaviorId": b.behavior_id, "param1": b.param1, "param2": b.param2}
            for b in item.bindings
        ],
    }


def layouts(value: m.PhysicalLayouts) -> dict[str, Any]:
    return {
        "activeLayoutIndex": value.active_layout_index,
        "layouts": [
            {
                "name": layout.name,
                "keys": [
                    {"width": k.width, "height": k.height, "x": k.x, "y": k.y,
                     "r": k.r, "rx": k.rx, "ry": k.ry}
                    for k in layout.keys
                ],
            }
            for layout in value.layouts
        ],
    }


def add_layer(details: m.AddLayerResponseDetails) -> dict[str, Any]:
    return {
        "index": details.index,
        "layer": layer(details.layer) if details.layer is not None else None,
    }


def behaviors(details: dict[int, m.GetBehaviorDetailsResponse]) -> dict[str, Any]:
    """Object keyed by the behavior id as a string."""
    return {str(key): behavior(details[key]) for key in sorted(details)}


def behavior(item: m.GetBehaviorDetailsResponse) -> dict[str, Any]:
    return {
        "id": item.id,
        "displayName": item.display_name,
        "metadata": [
            {
                "param1": [parameter(p) for p in group.param1],
                "param2": [parameter(p) for p in group.param2],
            }
            for group in item.metadata
        ],
    }


def parameter(item: m.BehaviorParameterValueDescription) -> dict[str, Any]:
    out: dict[str, Any] = {"name": item.name}
    if item.nil is not None:
        out["type"] = "nil"
    elif item.constant is not None:
        out.update(type="constant", value=item.constant)
    elif item.range is not None:
        out.update(type="range", min=item.range.min, max=item.range.max)
    elif item.hid_usage is not None:
        out.update(
            type="hidUsage",
            keyboardMax=item.hid_usage.keyboard_max,
            consumerMax=item.hid_usage.consumer_max,
        )
    elif item.layer_id is not None:
        out["type"] = "layerId"
    else:
        out["type"] = "unknown"
    return out


def lock_name(state: m.LockState | None) -> str | None:
    return state.name if state is not None else None


# --- combos (fork subsystem 6) ----------------------------------------------


def combos(value: m.Combos | None) -> dict[str, Any]:
    """The GetCombos reply. supported is false when the firmware has no combos subsystem."""
    if value is None:
        return {"supported": False, "combos": [], "maxCombos": 0, "maxKeysPerCombo": 0}
    return {
        "supported": True,
        "combos": [combo_entry(entry) for entry in value.combos],
        "maxCombos": value.max_combos,
        "maxKeysPerCombo": value.max_keys_per_combo,
    }


def combo_entry(entry: m.ComboEntry) -> dict[str, Any]:
    combo = entry.combo if entry.combo is not None else m.Combo()
    return {"index": entry.index, **combo_fields(combo)}


def combo_fields(combo: m.Combo) -> dict[str, Any]:
    binding = combo.binding if combo.binding is not None else m.BehaviorBinding()
    return {
        "keyPositions": list(combo.key_positions),
        "layers": combo.layers,
        "binding": {
            "behaviorId": binding.behavior_id,
            "param1": binding.param1,
            "param2": binding.param2,
        },
        "timeoutMs": combo.timeout_ms,
        "requirePriorIdleMs": combo.require_prior_idle_ms,
        "slowRelease": combo.slow_release,
    }


def combo_added(details: m.AddComboResponseDetails) -> dict[str, Any]:
    return {"index": details.index}


def parse_json_text(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise BadArgument(f"not JSON: {exc}") from exc


def indexed_combo_from_json(data: object) -> tuple[int, m.Combo]:
    """The SetCombo argument: a combo object with its slot index."""
    if not isinstance(data, dict):
        raise BadArgument("the combo must be a JSON object")
    index = _int(data.get("index"), "index", 0, UINT32_MAX)
    return index, combo_from_json(data)


def combo_from_json(data: object) -> m.Combo:
    """A combo object as the editor sends it. An index key is not read here (AddCombo ignores it)."""
    if not isinstance(data, dict):
        raise BadArgument("the combo must be a JSON object")
    positions = data.get("keyPositions")
    if not isinstance(positions, list):
        raise BadArgument("keyPositions must be a list")
    binding = data.get("binding")
    if not isinstance(binding, dict):
        raise BadArgument("binding must be a JSON object")
    return m.Combo(
        key_positions=[_int(p, f"keyPositions[{n}]", 0, INT32_MAX) for n, p in enumerate(positions)],
        layers=_int(data.get("layers"), "layers", 0, UINT32_MAX),
        binding=m.BehaviorBinding(
            behavior_id=_int(binding.get("behaviorId"), "binding.behaviorId", INT32_MIN, INT32_MAX),
            param1=_int(binding.get("param1"), "binding.param1", 0, UINT32_MAX),
            param2=_int(binding.get("param2"), "binding.param2", 0, UINT32_MAX),
        ),
        timeout_ms=_int(data.get("timeoutMs"), "timeoutMs", -1, INT32_MAX),
        require_prior_idle_ms=_int(
            data.get("requirePriorIdleMs"), "requirePriorIdleMs", -1, INT32_MAX
        ),
        slow_release=_bool(data.get("slowRelease"), "slowRelease"),
    )


def _int(value: object, name: str, low: int, high: int) -> int:
    if type(value) is not int:
        raise BadArgument(f"{name} must be an integer")
    if not low <= value <= high:
        raise BadArgument(f"{name} must be from {low} to {high}")
    return value


def _bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise BadArgument(f"{name} must be true or false")
    return value


def dump_summary(snapshot: Snapshot) -> dict[str, Any]:
    return {
        "combos": _combo_summary(snapshot.combos),
        "device": {"name": snapshot.device_name, "serialNumber": snapshot.serial.hex()},
        "lockState": lock_name(snapshot.lock_state),
        "unsavedChanges": snapshot.unsaved,
        "physicalLayouts": {
            "activeLayoutIndex": snapshot.layouts.active_layout_index,
            "layouts": [
                {"name": layout.name, "keyCount": len(layout.keys)}
                for layout in snapshot.layouts.layouts
            ],
        },
        "keymap": {
            "availableLayers": snapshot.keymap.available_layers,
            "maxLayerNameLength": snapshot.keymap.max_layer_name_length,
            "layers": [
                {"id": item.id, "name": item.name, "bindingCount": len(item.bindings)}
                for item in snapshot.keymap.layers
            ],
        },
        "behaviors": [
            {"id": key, "displayName": snapshot.behaviors[key].display_name}
            for key in sorted(snapshot.behaviors)
        ],
    }


def _combo_summary(value: m.Combos | None) -> dict[str, Any]:
    if value is None:
        return {"supported": False}
    return {
        "supported": True,
        "count": len(value.combos),
        "maxCombos": value.max_combos,
        "maxKeysPerCombo": value.max_keys_per_combo,
    }


def backup_document(snapshot: Snapshot, timestamp: str) -> dict[str, Any]:
    return {
        "timestamp": timestamp,
        "device": {"name": snapshot.device_name, "serialNumber": snapshot.serial.hex()},
        "lockState": lock_name(snapshot.lock_state),
        "unsavedChanges": snapshot.unsaved,
        "physicalLayouts": layouts(snapshot.layouts),
        "keymap": keymap(snapshot.keymap),
        "behaviors": behaviors(snapshot.behaviors),
        "combos": combos(snapshot.combos),
    }


def write_backup(path: str | Path, document: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
