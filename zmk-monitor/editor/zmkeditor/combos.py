"""Combo rules for the editor: the GetCombos JSON, the draft of one combo, its checks and labels.

Pure: no Qt, no I/O.

A combo is a set of 2 to max_keys physical keys (key positions). Pressing them together sends the
output binding. layers is a bit mask of layer IDs: bit n is the layer with ID n. 0 means all layers.
timeout_ms and require_prior_idle_ms use -1 for the firmware default.

A draft is a combo that the editor is changing. Its output is a binding draft (binding.py), so the
binding panel can edit it. errors() lists the combo problems. The output binding is checked with
binding.errors(). The keyboard checks the values too, but it answers with a code only.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from . import binding, labels, model

MIN_KEYS = 2
DEFAULT_MS = -1
TIMEOUT_MAX_MS = 10000
LAYER_BITS = 32  # a layer ID is one bit of the 32-bit layer mask
UINT32_MAX = 0xFFFFFFFF


@dataclass(frozen=True)
class Combo:
    index: int
    key_positions: tuple[int, ...]
    layers: int
    binding: model.Binding
    timeout_ms: int
    require_prior_idle_ms: int
    slow_release: bool


@dataclass(frozen=True)
class Combos:
    """The GetCombos reply. supported is False when the firmware has no combo editing."""

    supported: bool
    combos: tuple[Combo, ...]
    max_combos: int
    max_keys: int


@dataclass(frozen=True)
class Draft:
    """A combo being edited. index is None for a new combo. output.key_index is -1 (not a key)."""

    index: int | None
    key_positions: tuple[int, ...]
    layers: int
    timeout_ms: int
    require_prior_idle_ms: int
    slow_release: bool
    output: binding.Draft


def parse(data: Mapping[str, Any]) -> Combos:
    return Combos(
        supported=bool(data["supported"]),
        combos=tuple(_combo(item) for item in data["combos"]),
        max_combos=int(data["maxCombos"]),
        max_keys=int(data["maxKeysPerCombo"]),
    )


def _combo(item: Mapping[str, Any]) -> Combo:
    output = item["binding"]
    return Combo(
        index=int(item["index"]),
        key_positions=tuple(int(position) for position in item["keyPositions"]),
        layers=int(item["layers"]),
        binding=model.Binding(int(output["behaviorId"]), int(output["param1"]), int(output["param2"])),
        timeout_ms=int(item["timeoutMs"]),
        require_prior_idle_ms=int(item["requirePriorIdleMs"]),
        slow_release=bool(item["slowRelease"]),
    )


def new_draft(output: binding.Draft) -> Draft:
    return Draft(None, (), 0, DEFAULT_MS, DEFAULT_MS, False, output)


def draft_from(combo: Combo) -> Draft:
    return Draft(
        index=combo.index,
        key_positions=tuple(sorted(combo.key_positions)),
        layers=combo.layers,
        timeout_ms=combo.timeout_ms,
        require_prior_idle_ms=combo.require_prior_idle_ms,
        slow_release=combo.slow_release,
        output=binding.draft_from_binding(-1, combo.binding),
    )


def toggle_key(draft: Draft, position: int) -> Draft:
    """Add a key position, or remove it when it is picked. The positions stay sorted."""
    if position in draft.key_positions:
        return replace(draft, key_positions=tuple(p for p in draft.key_positions if p != position))
    return replace(draft, key_positions=tuple(sorted((*draft.key_positions, position))))


def toggle_layer(draft: Draft, layer_id: int) -> Draft:
    """Flip the bit of one layer. A layer ID that does not fit the mask is ignored."""
    if not 0 <= layer_id < LAYER_BITS:
        return draft
    return replace(draft, layers=draft.layers ^ (1 << layer_id))


def layer_ids(mask: int) -> tuple[int, ...]:
    """The layer IDs whose bits are set in mask, in order."""
    return tuple(bit for bit in range(LAYER_BITS) if mask >> bit & 1)


def errors(
    draft: Draft,
    *,
    existing: Sequence[Combo],
    key_count: int,
    max_keys: int,
    max_combos: int,
    layers: Sequence[model.Layer],
) -> tuple[str, ...]:
    """Every problem of the combo itself (not of its output binding). An empty tuple means it is valid."""
    problems: list[str] = []
    keys = draft.key_positions
    if len(keys) < MIN_KEYS:
        problems.append(f"Pick at least {MIN_KEYS} keys.")
    elif len(keys) > max_keys:
        problems.append(f"A combo can have at most {max_keys} keys.")
    if len(set(keys)) != len(keys):
        problems.append("A key is picked more than once.")
    for position in dict.fromkeys(keys):
        if not 0 <= position < key_count:
            problems.append(f"Key {position} does not exist on this keyboard.")
    if not 0 <= draft.layers <= UINT32_MAX:
        problems.append("The layer mask is not a 32-bit value.")
    known = {layer.id for layer in layers}
    for layer_id in layer_ids(draft.layers):
        if layer_id not in known:
            problems.append(f"Layer {layer_id} does not exist.")
    for name, value in (("Timeout", draft.timeout_ms), ("Require prior idle", draft.require_prior_idle_ms)):
        if not DEFAULT_MS <= value <= TIMEOUT_MAX_MS:
            problems.append(f"{name} must be -1 (default) or from 0 to {TIMEOUT_MAX_MS} ms.")
    if draft.index is None and len(existing) >= max_combos:
        problems.append(f"All {max_combos} combo slots are in use.")
    if draft.index is not None and all(combo.index != draft.index for combo in existing):
        problems.append(f"Combo {draft.index} does not exist any more.")
    if len(keys) >= MIN_KEYS:
        for other in existing:
            if other.index != draft.index and set(other.key_positions) == set(keys):
                if _layers_overlap(other.layers, draft.layers):
                    problems.append(
                        f"Combo {other.index} already uses these keys on an overlapping layer."
                    )
    return tuple(problems)


def _layers_overlap(first: int, second: int) -> bool:
    """Mask 0 means all layers, so it overlaps every mask."""
    return first == 0 or second == 0 or first & second != 0


def request_json(draft: Draft) -> dict[str, Any]:
    """The JSON of SetCombo (with index) or AddCombo (without). Keys are sorted."""
    body: dict[str, Any] = {
        "keyPositions": sorted(draft.key_positions),
        "layers": draft.layers,
        "binding": {
            "behaviorId": draft.output.behavior_id,
            "param1": draft.output.param1,
            "param2": draft.output.param2,
        },
        "timeoutMs": draft.timeout_ms,
        "requirePriorIdleMs": draft.require_prior_idle_ms,
        "slowRelease": draft.slow_release,
    }
    if draft.index is not None:
        body["index"] = draft.index
    return body


def key_label(position: int, bindings: Sequence[model.Binding], behaviors: Mapping[int, model.Behavior],
              layers: Sequence[model.Layer]) -> str:
    """The label of a key of the current layer on one line. A position that has no binding is shown as a number."""
    if 0 <= position < len(bindings):
        view = labels.render(bindings[position], behaviors, layers)
        if view.text:
            return " ".join(view.lines)
    return f"key {position}"


def output_label(output: model.Binding, behaviors: Mapping[int, model.Behavior],
                 layers: Sequence[model.Layer]) -> tuple[str, str]:
    """The label and the tooltip of an output binding."""
    view = labels.render(output, behaviors, layers)
    return " ".join(view.lines) or "none", view.tooltip


def layers_text(mask: int, layers: Sequence[model.Layer]) -> str:
    if mask == 0:
        return "all layers"
    names = {layer.id: layer.name for layer in layers}
    return ", ".join(names.get(layer_id, f"#{layer_id}") for layer_id in layer_ids(mask))


def timeout_text(milliseconds: int) -> str:
    return "default" if milliseconds == DEFAULT_MS else f"{milliseconds} ms"


def row(
    combo: Combo,
    bindings: Sequence[model.Binding],
    behaviors: Mapping[int, model.Behavior],
    layers: Sequence[model.Layer],
) -> dict[str, Any]:
    """One line of the combo list. The key labels come from the layer that the page shows."""
    text, tooltip = output_label(combo.binding, behaviors, layers)
    chips = [key_label(p, bindings, behaviors, layers) for p in sorted(combo.key_positions)]
    return {
        "index": combo.index,
        "keys": " + ".join(chips),
        "keyChips": chips,
        "keyPositions": sorted(combo.key_positions),
        "output": text,
        "outputTooltip": tooltip,
        "layers": layers_text(combo.layers, layers),
        "timeout": timeout_text(combo.timeout_ms),
        "requirePriorIdle": timeout_text(combo.require_prior_idle_ms),
        "slowRelease": combo.slow_release,
    }


def inactive_view() -> dict[str, Any]:
    return {
        "active": False,
        "isNew": False,
        "index": -1,
        "keyPositions": [],
        "maxKeys": 0,
        "layers": [],
        "layersMask": 0,
        "timeoutMs": DEFAULT_MS,
        "requirePriorIdleMs": DEFAULT_MS,
        "slowRelease": False,
        "timeoutMin": DEFAULT_MS,
        "timeoutMax": TIMEOUT_MAX_MS,
        "errors": [],
        "valid": False,
    }


def draft_view(
    draft: Draft,
    *,
    layers: Sequence[model.Layer],
    max_keys: int,
    problems: Sequence[str],
    valid: bool,
) -> dict[str, Any]:
    """The form of the combo editor. problems are the combo errors; valid also needs the output binding."""
    return {
        "active": True,
        "isNew": draft.index is None,
        "index": -1 if draft.index is None else draft.index,
        "keyPositions": list(draft.key_positions),
        "maxKeys": max_keys,
        "layers": [
            {"id": layer.id, "name": layer.name, "checked": bool(draft.layers >> layer.id & 1)}
            for layer in layers
            if layer.id < LAYER_BITS
        ],
        "layersMask": draft.layers,
        "timeoutMs": draft.timeout_ms,
        "requirePriorIdleMs": draft.require_prior_idle_ms,
        "slowRelease": draft.slow_release,
        "timeoutMin": DEFAULT_MS,
        "timeoutMax": TIMEOUT_MAX_MS,
        "errors": list(problems),
        "valid": valid,
    }
