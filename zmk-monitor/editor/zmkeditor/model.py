"""Data model of the daemon JSON: behaviors, physical layouts and keymap. Pure: no Qt, no I/O.

The daemon sends plain dicts (see README, D-Bus API). parse_* turns them into frozen
dataclasses. A parameter type that the editor does not know becomes kind "unknown":
the key still shows, and the editor refuses to write that parameter.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from zmkmon import hid

from .hid_picker import usage_error

NIL = "nil"
CONSTANT = "constant"
RANGE = "range"
HID_USAGE = "hidUsage"
LAYER_ID = "layerId"
UNKNOWN = "unknown"
NONE = "none"  # no parameter: no descriptor, or only nil descriptors

U32_MAX = 0xFFFFFFFF


@dataclass(frozen=True)
class Descriptor:
    """One allowed value (or range, or type) of a parameter, from the behavior metadata."""

    name: str
    kind: str
    value: int = 0  # constant
    minimum: int = 0  # range
    maximum: int = 0  # range
    keyboard_max: int = 0  # hidUsage
    consumer_max: int = 0  # hidUsage

    def accepts(self, value: int) -> bool:
        if self.kind == NIL:
            return value == 0
        if self.kind == CONSTANT:
            return value == self.value
        if self.kind == RANGE:
            return self.minimum <= value <= self.maximum
        if self.kind == HID_USAGE:
            return usage_error(value, self.keyboard_max, self.consumer_max) is None
        if self.kind == LAYER_ID:
            return True  # the layer list decides; see binding.py
        return False


@dataclass(frozen=True)
class ParamGroup:
    """One metadata set: the allowed values of parameter 1 and, for them, of parameter 2."""

    param1: tuple[Descriptor, ...]
    param2: tuple[Descriptor, ...]


@dataclass(frozen=True)
class Behavior:
    id: int
    display_name: str
    groups: tuple[ParamGroup, ...]

    def group_for(self, param1: int) -> ParamGroup | None:
        """The metadata set that matches param1, or None when the behavior has no parameters.

        A constant value is an exact match and wins. Otherwise a range, HID or layer set
        that accepts the value is used. If none matches, the first set is used.
        """
        if not self.groups:
            return None
        for group in self.groups:
            if any(d.kind == CONSTANT and d.value == param1 for d in group.param1):
                return group
        for group in self.groups:
            if any(d.kind != CONSTANT and d.accepts(param1) for d in group.param1):
                return group
        return self.groups[0]


@dataclass(frozen=True)
class Binding:
    behavior_id: int
    param1: int
    param2: int


@dataclass(frozen=True)
class Layer:
    id: int  # stable layer ID; the value of layer parameters
    name: str
    bindings: tuple[Binding, ...]


@dataclass(frozen=True)
class Keymap:
    layers: tuple[Layer, ...]
    available_layers: int
    max_layer_name_length: int


@dataclass(frozen=True)
class PhysicalKey:
    """One key. Units: 1/100 key. r is the rotation in 1/100 degree (positive = clockwise on
    screen). rx and ry are the rotation origin in the same layout coordinates as x and y."""

    width: int
    height: int
    x: int
    y: int
    r: int
    rx: int
    ry: int


@dataclass(frozen=True)
class PhysicalLayout:
    name: str
    keys: tuple[PhysicalKey, ...]


@dataclass(frozen=True)
class PhysicalLayouts:
    active_index: int
    layouts: tuple[PhysicalLayout, ...]

    def active(self) -> PhysicalLayout | None:
        if 0 <= self.active_index < len(self.layouts):
            return self.layouts[self.active_index]
        return None


def kind_of(descs: Sequence[Descriptor]) -> str:
    """The kind of a parameter: the first non-nil descriptor, or NONE."""
    for desc in descs:
        if desc.kind != NIL:
            return desc.kind
    return NONE


def describe_value(descs: Sequence[Descriptor], value: int, layer_names: Mapping[int, str]) -> str:
    """Short text for a parameter value: a constant name, a layer name, a key label, or the number."""
    kind = kind_of(descs)
    if kind == NONE:
        return ""
    for desc in descs:
        if desc.kind == CONSTANT and desc.value == value:
            return desc.name
    if kind == LAYER_ID:
        return layer_names.get(value, f"#{value}")
    if kind == HID_USAGE:
        return "" if value == 0 else hid.label(value)
    return str(value)


def parse_behaviors(data: Mapping[str, Any]) -> dict[int, Behavior]:
    """GetBehaviors JSON: an object keyed by the behavior id as a string."""
    return {int(key): _behavior(value) for key, value in data.items()}


def parse_keymap(data: Mapping[str, Any]) -> Keymap:
    return Keymap(
        layers=tuple(_layer(item) for item in data["layers"]),
        available_layers=int(data["availableLayers"]),
        max_layer_name_length=int(data["maxLayerNameLength"]),
    )


def parse_layouts(data: Mapping[str, Any]) -> PhysicalLayouts:
    return PhysicalLayouts(
        active_index=int(data["activeLayoutIndex"]),
        layouts=tuple(
            PhysicalLayout(
                name=str(item["name"]),
                keys=tuple(_key(key) for key in item["keys"]),
            )
            for item in data["layouts"]
        ),
    )


def _behavior(item: Mapping[str, Any]) -> Behavior:
    groups = tuple(
        ParamGroup(
            param1=tuple(_descriptor(d) for d in group.get("param1", [])),
            param2=tuple(_descriptor(d) for d in group.get("param2", [])),
        )
        for group in item.get("metadata", [])
    )
    return Behavior(id=int(item["id"]), display_name=str(item["displayName"]), groups=groups)


def _descriptor(item: Mapping[str, Any]) -> Descriptor:
    name = str(item.get("name", ""))
    kind = item.get("type")
    if kind == NIL:
        return Descriptor(name, NIL)
    if kind == CONSTANT:
        return Descriptor(name, CONSTANT, value=int(item["value"]))
    if kind == RANGE:
        return Descriptor(name, RANGE, minimum=int(item["min"]), maximum=int(item["max"]))
    if kind == HID_USAGE:
        return Descriptor(
            name,
            HID_USAGE,
            keyboard_max=int(item["keyboardMax"]),
            consumer_max=int(item["consumerMax"]),
        )
    if kind == LAYER_ID:
        return Descriptor(name, LAYER_ID)
    return Descriptor(name, UNKNOWN)


def _layer(item: Mapping[str, Any]) -> Layer:
    return Layer(
        id=int(item["id"]),
        name=str(item["name"]),
        bindings=tuple(
            Binding(int(b["behaviorId"]), int(b["param1"]), int(b["param2"])) for b in item["bindings"]
        ),
    )


def _key(item: Mapping[str, Any]) -> PhysicalKey:
    return PhysicalKey(
        width=int(item["width"]),
        height=int(item["height"]),
        x=int(item["x"]),
        y=int(item["y"]),
        r=int(item["r"]),
        rx=int(item["rx"]),
        ry=int(item["ry"]),
    )
