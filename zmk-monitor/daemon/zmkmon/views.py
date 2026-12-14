"""JSON shapes of the Studio data: D-Bus replies, the dump summary and the backup file.

Every function returns plain dicts and lists. Callers encode them with json.
"""

import json
from pathlib import Path
from typing import Any

from . import messages as m
from .session import Snapshot

OK_REPLY: dict[str, Any] = {"ok": True}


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


def dump_summary(snapshot: Snapshot) -> dict[str, Any]:
    return {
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


def backup_document(snapshot: Snapshot, timestamp: str) -> dict[str, Any]:
    return {
        "timestamp": timestamp,
        "device": {"name": snapshot.device_name, "serialNumber": snapshot.serial.hex()},
        "lockState": lock_name(snapshot.lock_state),
        "unsavedChanges": snapshot.unsaved,
        "physicalLayouts": layouts(snapshot.layouts),
        "keymap": keymap(snapshot.keymap),
        "behaviors": behaviors(snapshot.behaviors),
    }


def write_backup(path: str | Path, document: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
