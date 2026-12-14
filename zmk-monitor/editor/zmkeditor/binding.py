"""Binding draft: the values that the binding editor changes, with defaults and checks. Pure: no Qt.

A draft is a binding that is not written yet. controls() says which input the editor shows for
each parameter, and errors() says why the draft cannot be written. The daemon does not check
the values, so every check here must pass before SetBinding is sent.

Layer parameters hold the layer ID (Layer.id), not the index: ZMK activates a layer by its ID.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from . import model
from .hid_picker import compose, usage_error

NONE_KIND = model.NONE
_KEY_KINDS = (model.HID_USAGE, model.LAYER_ID)


@dataclass(frozen=True)
class Draft:
    key_index: int
    behavior_id: int
    param1: int
    param2: int

    def to_binding(self) -> model.Binding:
        return model.Binding(self.behavior_id, self.param1, self.param2)


@dataclass(frozen=True)
class Option:
    value: int
    name: str


@dataclass(frozen=True)
class Control:
    """The input for one parameter. kind is none, constant, range, hidUsage, layerId or unknown."""

    slot: int  # 1 or 2
    kind: str
    label: str
    value: int
    text: str  # what the current value means, for display
    options: tuple[Option, ...] = ()  # constant names or layer names
    index: int = -1  # position of value in options, -1 when not listed
    minimum: int = 0
    maximum: int = 0
    keyboard_max: int = 0
    consumer_max: int = 0


def draft_from_binding(key_index: int, binding: model.Binding) -> Draft:
    return Draft(key_index, binding.behavior_id, binding.param1, binding.param2)


def default_value(descs: Sequence[model.Descriptor], layers: Sequence[model.Layer]) -> int:
    """The value a new parameter gets: the first constant, the range minimum, the first layer, else 0."""
    kind = model.kind_of(descs)
    if kind == model.CONSTANT:
        return next(d.value for d in descs if d.kind == model.CONSTANT)
    if kind == model.RANGE:
        return next(d.minimum for d in descs if d.kind == model.RANGE)
    if kind == model.LAYER_ID and layers:
        return layers[0].id
    return 0


def change_behavior(key_index: int, behavior: model.Behavior, layers: Sequence[model.Layer]) -> Draft:
    """A new draft for another behavior, with default parameters."""
    if not behavior.groups:
        return Draft(key_index, behavior.id, 0, 0)
    param1 = default_value(behavior.groups[0].param1, layers)
    group = behavior.group_for(param1)
    param2 = default_value(group.param2, layers) if group is not None else 0
    return Draft(key_index, behavior.id, param1, param2)


def change_param1(
    draft: Draft, behavior: model.Behavior, value: int, layers: Sequence[model.Layer]
) -> Draft:
    """Set parameter 1. Parameter 2 keeps its value when the new metadata set still accepts it."""
    group = behavior.group_for(value)
    if group is None:
        return replace(draft, param1=value, param2=0)
    if _accepts(group.param2, draft.param2, layers):
        return replace(draft, param1=value)
    return replace(draft, param1=value, param2=default_value(group.param2, layers))


def change_param2(draft: Draft, value: int) -> Draft:
    return replace(draft, param2=value)


def set_param(
    draft: Draft, behavior: model.Behavior | None, slot: int, value: int, layers: Sequence[model.Layer]
) -> Draft:
    """Set parameter 1 (with the metadata of the behavior) or parameter 2."""
    if slot != 1:
        return change_param2(draft, value)
    if behavior is None:
        return replace(draft, param1=value)
    return change_param1(draft, behavior, value, layers)


def change_hid(draft: Draft, slot: int, usage: int, modifiers: int) -> Draft:
    """Set a HID parameter from a usage and the modifier bits."""
    value = compose(usage, modifiers)
    return replace(draft, param1=value) if slot == 1 else replace(draft, param2=value)


def controls(
    behavior: model.Behavior | None, draft: Draft, layers: Sequence[model.Layer]
) -> tuple[Control, Control]:
    """The inputs of parameters 1 and 2 for the draft. Parameters the behavior does not use are NONE."""
    group = behavior.group_for(draft.param1) if behavior is not None else None
    if group is None:
        return (_unused(1, draft.param1), _unused(2, draft.param2))
    paired = _is_hold_tap(group)
    return (
        _control(1, group.param1, draft.param1, layers, paired),
        _control(2, group.param2, draft.param2, layers, paired),
    )


def errors(
    behavior: model.Behavior | None, draft: Draft, layers: Sequence[model.Layer]
) -> tuple[str, ...]:
    """Every reason the draft cannot be written. An empty tuple means the draft is valid."""
    if behavior is None:
        return ("Choose a behavior.",)
    problems: list[str] = []
    for value in (draft.param1, draft.param2):
        if not 0 <= value <= model.U32_MAX:
            problems.append(f"{value} is not a 32-bit value.")
    if problems:
        return tuple(problems)
    group = behavior.group_for(draft.param1)
    if group is None:
        if draft.param1 or draft.param2:
            return (f"{behavior.display_name} has no parameters. Both values must be 0.",)
        return ()
    paired = _is_hold_tap(group)
    for slot, descs, value in ((1, group.param1, draft.param1), (2, group.param2, draft.param2)):
        problem = _slot_error(slot, descs, value, layers, paired)
        if problem is not None:
            problems.append(problem)
    return tuple(problems)


def _accepts(descs: Sequence[model.Descriptor], value: int, layers: Sequence[model.Layer]) -> bool:
    kind = model.kind_of(descs)
    if kind == NONE_KIND:
        return value == 0
    if kind == model.LAYER_ID:
        return any(layer.id == value for layer in layers)
    return any(d.kind != model.NIL and d.accepts(value) for d in descs)


def _unused(slot: int, value: int) -> Control:
    return Control(slot=slot, kind=NONE_KIND, label="", value=value, text="")


def _is_hold_tap(group: model.ParamGroup) -> bool:
    """Two key or layer parameters: a hold-tap. Parameter 1 is the hold, parameter 2 the tap."""
    return model.kind_of(group.param1) in _KEY_KINDS and model.kind_of(group.param2) in _KEY_KINDS


def _control(
    slot: int,
    descs: Sequence[model.Descriptor],
    value: int,
    layers: Sequence[model.Layer],
    paired: bool,
) -> Control:
    kind = model.kind_of(descs)
    if kind == NONE_KIND:
        return _unused(slot, value)
    label = _label(slot, descs, kind, paired)
    text = model.describe_value(descs, value, {layer.id: layer.name for layer in layers})
    if kind == model.CONSTANT:
        options = tuple(Option(d.value, d.name) for d in descs if d.kind == model.CONSTANT)
    elif kind == model.LAYER_ID:
        options = tuple(Option(layer.id, layer.name) for layer in layers)
    else:
        options = ()
    index = next((i for i, option in enumerate(options) if option.value == value), -1)
    range_desc = next((d for d in descs if d.kind == model.RANGE), None)
    hid_desc = next((d for d in descs if d.kind == model.HID_USAGE), None)
    return Control(
        slot=slot,
        kind=kind,
        label=label,
        value=value,
        text=text,
        options=options,
        index=index,
        minimum=range_desc.minimum if range_desc else 0,
        maximum=range_desc.maximum if range_desc else 0,
        keyboard_max=hid_desc.keyboard_max if hid_desc else 0,
        consumer_max=hid_desc.consumer_max if hid_desc else 0,
    )


def _label(slot: int, descs: Sequence[model.Descriptor], kind: str, paired: bool) -> str:
    """Name of a parameter: the metadata name of a key, layer or range; "Hold" or "Tap" in a hold-tap."""
    if paired and kind in _KEY_KINDS:
        return "Hold" if slot == 1 else "Tap"
    if kind in (model.HID_USAGE, model.LAYER_ID, model.RANGE):
        return next(d.name for d in descs if d.kind == kind)
    return f"Parameter {slot}"


def _slot_error(
    slot: int,
    descs: Sequence[model.Descriptor],
    value: int,
    layers: Sequence[model.Layer],
    paired: bool,
) -> str | None:
    kind = model.kind_of(descs)
    label = _label(slot, descs, kind, paired)
    if kind == NONE_KIND:
        return None if value == 0 else f"Parameter {slot} is not used. It must be 0."
    if kind == model.CONSTANT:
        if any(d.kind == model.CONSTANT and d.value == value for d in descs):
            return None
        return f"{label}: {value} is not one of the listed values."
    if kind == model.RANGE:
        desc = next(d for d in descs if d.kind == model.RANGE)
        if desc.minimum <= value <= desc.maximum:
            return None
        return f"{label} must be from {desc.minimum} to {desc.maximum}."
    if kind == model.HID_USAGE:
        desc = next(d for d in descs if d.kind == model.HID_USAGE)
        problem = usage_error(value, desc.keyboard_max, desc.consumer_max)
        return None if problem is None else f"{label}: {problem}."
    if kind == model.LAYER_ID:
        if any(layer.id == value for layer in layers):
            return None
        return f"{label}: layer {value} does not exist."
    return f"Parameter {slot} has a type that this editor cannot write."
