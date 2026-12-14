"""Live keymap to ZMK keymap text (the layout of the repo's sofle.keymap).

export_keymap() reads the JSON backup (zmkmon backup) and the repo keymap file. It returns the
repo file where each layer node gets two changes: the bindings block (rendered from the live
keymap) and the display-name (the live layer name). Includes, defines, behaviors, combos,
macros, sensor-bindings and comments stay as they are.

Rules:
- The n-th layer node of the repo keymap is the live layer at index n.
- A live binding whose ZMK meaning equals the repo's binding keeps the repo spelling
  (for example "&kp K_CMENU" when the live value is the same usage as K_APP).
- A layer parameter uses the repo's #define name for the layer index, else the index number.
- A binding that cannot be written as ZMK text (unknown behavior, parameter or metadata) raises
  ExportError with the layer, key, behavior id and parameters. No value is guessed.

Keys are placed in rows by their y position (one row per KEY_UNIT). Rotation is not used.
The module reads its inputs only. It needs no device and no bus.
"""

import json
import math
import re
from pathlib import Path
from typing import Any, NamedTuple

from . import hid

KEY_UNIT = 100

# Studio behavior display name -> devicetree label (ZMK v0.3.0 app/dts/behaviors/*.dtsi).
# Behaviors defined in the repo keymap (tap_preferred, home_row_mod_left, ...) are read
# from the repo file instead.
BUILTIN_LABELS: dict[str, str] = {
    "Key Press": "&kp",
    "Mouse Key Press": "&mkp",
    "mouse_move": "&mmv",
    "mouse_scroll": "&msc",
    "Transparent": "&trans",
    "None": "&none",
    "Momentary Layer": "&mo",
    "Toggle Layer": "&tog",
    "To Layer": "&to",
    "Layer-Tap": "&lt",
    "Mod-Tap": "&mt",
    "Sticky Key": "&sk",
    "Sticky Layer": "&sl",
    "Key Toggle": "&kt",
    "Key Repeat": "&key_repeat",
    "Caps Word": "&caps_word",
    "Grave/Escape": "&gresc",
    "Bluetooth": "&bt",
    "Output Selection": "&out",
    "External Power": "&ext_power",
    "Reset": "&sys_reset",
    "Bootloader": "&bootloader",
    "Studio Unlock": "&studio_unlock",
    "enc_key_press": "&inc_dec_kp",
}

# Behaviors with no parameter: the backup lists no metadata and both values must be 0.
NO_PARAMETER_LABELS = frozenset(
    {"&trans", "&none", "&caps_word", "&key_repeat", "&studio_unlock", "&sys_reset", "&bootloader", "&gresc"}
)

# ZMK names of constant parameters: (label, parameter slot 0 or 1) -> {value: name}.
# Sources: dt-bindings/zmk/bt.h, outputs.h, ext_power.h, pointing.h (MB1..MB5 = BIT(0..4)).
CONSTANT_NAMES: dict[tuple[str, int], dict[int, str]] = {
    ("&bt", 0): {0: "BT_CLR", 1: "BT_NXT", 2: "BT_PRV", 3: "BT_SEL", 4: "BT_CLR_ALL", 5: "BT_DISC"},
    ("&out", 0): {0: "OUT_TOG", 1: "OUT_USB", 2: "OUT_BLE"},
    ("&mkp", 0): {1: "MB1", 2: "MB2", 4: "MB3", 8: "MB4", 16: "MB5"},
    ("&ext_power", 0): {0: "EP_OFF", 1: "EP_ON", 2: "EP_TOG"},
}
_CONSTANT_VALUES: dict[tuple[str, int], dict[str, int]] = {
    key: {name: value for value, name in names.items()} for key, names in CONSTANT_NAMES.items()
}

_DEFINE_RE = re.compile(r"^[ \t]*#define[ \t]+(\w+)[ \t]+(\d+)[ \t]*$", re.M)
_CHILD_RE = re.compile(r"([\w-]+)\s*\{")
_LABEL_RE = re.compile(r"(\w+)\s*:\s*([\w-]+)\s*\{")


class ExportError(ValueError):
    """The backup or the repo keymap cannot be exported. The message lists every problem."""


class _Unrenderable(Exception):
    """One binding cannot be written. The caller adds the layer and key to the message."""


class _RepoLayer(NamedTuple):
    name_span: tuple[int, int]  # text inside the quotes of display-name
    block_span: tuple[int, int]  # text between "bindings = <" and ">;"
    indent: str  # whitespace before ">;"
    bindings: tuple[tuple[str, ...], ...]  # the binding tokens of the repo file


class _Repo(NamedTuple):
    text: str
    layers: tuple[_RepoLayer, ...]
    define_for_index: dict[int, str]
    index_for_define: dict[str, int]
    node_labels: dict[str, str]  # repo behavior node name -> "&label"


class _Context(NamedTuple):
    behaviors: dict[str, Any]
    layer_ids: tuple[int, ...]
    define_for_index: dict[int, str]
    index_for_define: dict[str, int]
    node_labels: dict[str, str]


def load_backup(path: str | Path) -> dict[str, Any]:
    """Read a backup JSON file written by "zmkmon backup"."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def export_keymap(backup: dict[str, Any], repo_keymap_text: str) -> str:
    """The repo keymap file with the live bindings and layer names. Raises ExportError."""
    repo = _parse_repo(repo_keymap_text)
    live_count = len(backup["keymap"]["layers"])
    if live_count != len(repo.layers):
        raise ExportError(
            f"the repo keymap has {len(repo.layers)} layer nodes, the keyboard has {live_count} layers"
        )
    blocks = _render_layers(backup, repo)
    edits: list[tuple[int, int, str]] = []
    for node, live, (_, block) in zip(repo.layers, backup["keymap"]["layers"], blocks):
        edits.append((*node.name_span, _escape(live["name"])))
        edits.append((*node.block_span, "\n" + block + "\n" + node.indent))
    text = repo.text
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    return text


def render_bindings(backup: dict[str, Any], repo_keymap_text: str) -> dict[str, str]:
    """Bindings text per live layer name, rows in the physical layout. Raises ExportError."""
    result: dict[str, str] = {}
    for name, block in _render_layers(backup, _parse_repo(repo_keymap_text)):
        if name in result:
            raise ExportError(f"two layers are named {name!r}; render_bindings needs unique names")
        result[name] = block
    return result


# --- rendering ----------------------------------------------------------------


def _render_layers(backup: dict[str, Any], repo: _Repo) -> list[tuple[str, str]]:
    layers = backup["keymap"]["layers"]
    keys = _layout_keys(backup)
    context = _Context(
        behaviors=backup.get("behaviors", {}),
        layer_ids=tuple(layer["id"] for layer in layers),
        define_for_index=repo.define_for_index,
        index_for_define=repo.index_for_define,
        node_labels=repo.node_labels,
    )
    problems: list[str] = []
    blocks: list[tuple[str, str]] = []
    for index, layer in enumerate(layers):
        name = layer["name"]
        bindings = layer["bindings"]
        if len(bindings) != len(keys):
            problems.append(
                f"layer {name!r} (index {index}) has {len(bindings)} bindings, "
                f"the layout has {len(keys)} keys"
            )
            continue
        repo_bindings = repo.layers[index].bindings if index < len(repo.layers) else ()
        cells: list[str] = []
        for key, binding in enumerate(bindings):
            repo_tokens = repo_bindings[key] if key < len(repo_bindings) else None
            try:
                cells.append(_render_binding(binding, context, repo_tokens))
            except _Unrenderable as exc:
                problems.append(_describe(index, name, key, binding, context, str(exc)))
                cells.append("?")
        blocks.append((name, _layout_block(cells, keys)))
    if problems:
        raise ExportError("\n".join(problems))
    return blocks


def _describe(index: int, name: str, key: int, binding: dict[str, Any], context: _Context, reason: str) -> str:
    behavior_id = binding["behaviorId"]
    display = context.behaviors.get(str(behavior_id), {}).get("displayName", "not in the backup")
    return (
        f"layer {name!r} (index {index}), key {key}, behavior {behavior_id} ({display}), "
        f"params (0x{binding['param1']:08X}, 0x{binding['param2']:08X}): {reason}"
    )


def _render_binding(binding: dict[str, Any], context: _Context, repo_tokens: tuple[str, ...] | None) -> str:
    """ZMK text of one live binding. The repo spelling is used when it denotes the same value."""
    behavior_id = binding["behaviorId"]
    p1, p2 = binding["param1"], binding["param2"]
    behavior = context.behaviors.get(str(behavior_id))
    if behavior is None:
        raise _Unrenderable("behavior id is not in the backup")
    label = _label_for(behavior["displayName"], context)
    if label is None:
        raise _Unrenderable(
            f"behavior {behavior['displayName']!r} has no devicetree label "
            "(not built in, and not a behavior node of the repo keymap)"
        )
    groups = behavior.get("metadata", [])
    if not groups:
        if label in NO_PARAMETER_LABELS and p1 == 0 and p2 == 0:
            return label
        raise _Unrenderable("the backup gives no parameter metadata for this behavior")
    group = next(
        (
            g
            for g in groups
            if _slot_accepts(g.get("param1", []), p1)
            and _slot_accepts(g.get("param2", []), p2)
        ),
        None,
    )
    if group is None:
        raise _Unrenderable(_refusal_reason(groups[0], p1, p2))
    parts = [
        _slot_text(p1, group.get("param1", []), label, 0, context),
        _slot_text(p2, group.get("param2", []), label, 1, context),
    ]
    while parts and parts[-1] is None:
        parts.pop()
    canonical = " ".join([label, *("0" if part is None else part for part in parts)])
    spelled = bool(repo_tokens) and repo_tokens[0] == label
    if spelled and _repo_tokens_match(repo_tokens[1:], group, (p1, p2), label, context):
        return " ".join(repo_tokens)
    return canonical


def _refusal_reason(group: dict[str, Any], p1: int, p2: int) -> str:
    """Why the first parameter set of the backup does not accept the parameters."""
    for slot, (value, descs) in enumerate(((p1, group.get("param1", [])), (p2, group.get("param2", [])))):
        if _slot_accepts(descs, value):
            continue
        if not descs:
            return f"parameter {slot + 1} must be 0"
        if any(d.get("type") == "hidUsage" for d in descs):
            try:
                hid.zmk_name(value)
            except hid.HidError as exc:
                return str(exc)
            return f"parameter {slot + 1} is outside the keycode range"
        kinds = ", ".join(sorted({d.get("type", "?") for d in descs}))
        return f"parameter {slot + 1} value {value} is not allowed (allowed: {kinds})"
    return "no parameter set of the backup accepts these parameters"


def _label_for(display_name: str, context: _Context) -> str | None:
    if display_name in BUILTIN_LABELS:
        return BUILTIN_LABELS[display_name]
    return context.node_labels.get(display_name)


def _slot_accepts(descs: list[dict[str, Any]], value: int) -> bool:
    if not descs:
        return value == 0
    return any(_matches(desc, value) for desc in descs)


def _matches(desc: dict[str, Any], value: int) -> bool:
    kind = desc.get("type")
    if kind == "nil":
        return value == 0
    if kind == "constant":
        return value == desc.get("value")
    if kind == "range":
        return desc.get("min", 0) <= value <= desc.get("max", -1)
    if kind == "hidUsage":
        try:
            fields = hid.split(value)
        except hid.HidError:
            return False
        if fields.page == hid.KEYBOARD_PAGE:
            return fields.usage <= desc.get("keyboardMax", -1)
        if fields.page == hid.CONSUMER_PAGE:
            return fields.usage <= desc.get("consumerMax", -1)
        return False
    if kind == "layerId":
        return True  # checked when the layer name is written
    return False


def _slot_text(value: int, descs: list[dict[str, Any]], label: str, slot: int, context: _Context) -> str | None:
    """ZMK text of one parameter, or None when the parameter is omitted (nil or no metadata)."""
    if not descs:
        return None
    desc = next(d for d in descs if _matches(d, value))
    kind = desc["type"]
    if kind == "nil":
        return None
    if kind == "constant":
        name = CONSTANT_NAMES.get((label, slot), {}).get(value)
        if name is None:
            raise _Unrenderable(f"no ZMK name for parameter {slot + 1} value {value} of {label}")
        return name
    if kind == "range":
        return str(value)
    if kind == "hidUsage":
        try:
            return hid.zmk_name(value)
        except hid.HidError as exc:
            raise _Unrenderable(str(exc)) from None
    if kind == "layerId":
        if value not in context.layer_ids:
            raise _Unrenderable(f"layer id {value} is not a layer of the keymap")
        index = context.layer_ids.index(value)
        return context.define_for_index.get(index, str(index))
    raise _Unrenderable(f"parameter type {kind!r} cannot be written")


def _repo_tokens_match(
    tokens: tuple[str, ...],
    group: dict[str, Any],
    values: tuple[int, int],
    label: str,
    context: _Context,
) -> bool:
    if len(tokens) > 2:
        return False
    descs_by_slot = (group.get("param1", []), group.get("param2", []))
    for slot, value in enumerate(values):
        if slot < len(tokens):
            if not _token_matches(tokens[slot], descs_by_slot[slot], value, label, slot, context):
                return False
        elif value != 0:
            return False
    return True


def _token_matches(
    token: str, descs: list[dict[str, Any]], value: int, label: str, slot: int, context: _Context
) -> bool:
    if not descs:
        return value == 0 and token == "0"
    for desc in descs:
        if not _matches(desc, value):
            continue
        kind = desc["type"]
        if kind == "nil" and token == "0":
            return True
        if kind == "constant" and _CONSTANT_VALUES.get((label, slot), {}).get(token) == value:
            return True
        if kind == "range" and token.isdigit() and int(token) == value:
            return True
        if kind == "hidUsage" and _encodes_to(token, value):
            return True
        if kind == "layerId" and _layer_id_for_token(token, context) == value:
            return True
    return False


def _encodes_to(token: str, value: int) -> bool:
    try:
        return hid.encode(token) == value
    except hid.HidError:
        return False


def _layer_id_for_token(token: str, context: _Context) -> int | None:
    index = context.index_for_define.get(token)
    if index is None and token.isdigit():
        index = int(token)
    if index is None or index >= len(context.layer_ids):
        return None
    return context.layer_ids[index]


def _layout_keys(backup: dict[str, Any]) -> list[dict[str, Any]]:
    layouts = backup["physicalLayouts"]
    active = layouts.get("activeLayoutIndex", 0)
    return layouts["layouts"][active]["keys"]


def _layout_block(cells: list[str], keys: list[dict[str, Any]]) -> str:
    """Cells in rows by y position. Each column is as wide as its widest cell."""
    rows: dict[int, list[tuple[int, str]]] = {}
    for key, cell in zip(keys, cells):
        row = math.floor(key["y"] / KEY_UNIT + 0.5)
        rows.setdefault(row, []).append((key["x"], cell))
    lines = [[cell for _, cell in sorted(rows[row], key=lambda item: item[0])] for row in sorted(rows)]
    widths: list[int] = []
    for line in lines:
        for column, cell in enumerate(line):
            if column == len(widths):
                widths.append(0)
            widths[column] = max(widths[column], len(cell))
    out = []
    for line in lines:
        padded = [cell.ljust(widths[column]) for column, cell in enumerate(line[:-1])]
        out.append(" ".join([*padded, line[-1]]))
    return "\n".join(out)


# --- repo keymap parsing ------------------------------------------------------


def _mask(text: str) -> str:
    """Same length as text, with comments and string contents replaced by spaces."""
    masked = re.sub(
        r"//[^\n]*|/\*.*?\*/",
        lambda m: re.sub(r"[^\n]", " ", m.group(0)),
        text,
        flags=re.S,
    )
    return re.sub(
        r'"(?:\\.|[^"\\\n])*"',
        lambda m: '"' + re.sub(r"[^\n]", " ", m.group(0)[1:-1]) + '"',
        masked,
    )


def _matching_brace(masked: str, open_index: int) -> int:
    depth = 0
    for index in range(open_index, len(masked)):
        if masked[index] == "{":
            depth += 1
        elif masked[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    raise ExportError("the repo keymap has an unclosed '{'")


def _group_bindings(tokens: list[str]) -> tuple[tuple[str, ...], ...]:
    groups: list[list[str]] = []
    for token in tokens:
        if token.startswith("&"):
            groups.append([token])
        elif groups:
            groups[-1].append(token)
        else:
            raise ExportError(f"the repo keymap bindings start with {token!r}, not a behavior")
    return tuple(tuple(group) for group in groups)


def _parse_repo(text: str) -> _Repo:
    masked = _mask(text)
    found = list(re.finditer(r"\bkeymap\s*\{", masked))
    if len(found) != 1:
        raise ExportError(f"the repo keymap needs one 'keymap {{' node, found {len(found)}")
    keymap_open = found[0].end() - 1
    keymap_close = _matching_brace(masked, keymap_open)

    layers: list[_RepoLayer] = []
    for match in _CHILD_RE.finditer(masked, keymap_open + 1, keymap_close):
        before = masked[keymap_open + 1 : match.start()]
        if before.count("{") != before.count("}"):
            continue  # a node inside another layer node
        node_open = match.end() - 1
        node_close = _matching_brace(masked, node_open)
        body = masked[node_open:node_close]
        display = re.search(r'display-name\s*=\s*"', body)
        bindings = re.search(r"bindings\s*=\s*<", body)
        if display is None or bindings is None:
            raise ExportError(f"keymap node {match.group(1)!r} has no display-name or no bindings")
        quote_open = node_open + display.end() - 1
        quote_close = masked.index('"', quote_open + 1)
        block_start = node_open + bindings.end()
        end_match = re.compile(r">\s*;").search(masked, block_start, node_close)
        if end_match is None:
            raise ExportError(f"keymap node {match.group(1)!r} has no '>;' after its bindings")
        block_end = end_match.start()
        line_start = masked.rfind("\n", 0, block_end) + 1
        indent = masked[line_start:block_end]
        if line_start <= block_start or indent.strip():
            raise ExportError(f"keymap node {match.group(1)!r}: '>;' must start its own line")
        layers.append(
            _RepoLayer(
                name_span=(quote_open + 1, quote_close),
                block_span=(block_start, block_end),
                indent=indent,
                bindings=_group_bindings(masked[block_start:block_end].split()),
            )
        )

    define_for_index: dict[int, str] = {}
    index_for_define: dict[str, int] = {}
    for name, value in _DEFINE_RE.findall(masked):
        define_for_index.setdefault(int(value), name)
        index_for_define.setdefault(name, int(value))
    node_labels: dict[str, str] = {}
    for label, node in _LABEL_RE.findall(masked):
        node_labels.setdefault(node, f"&{label}")
    return _Repo(
        text=text,
        layers=tuple(layers),
        define_for_index=define_for_index,
        index_for_define=index_for_define,
        node_labels=node_labels,
    )


def _escape(name: str) -> str:
    return name.replace("\\", "\\\\").replace('"', '\\"')
