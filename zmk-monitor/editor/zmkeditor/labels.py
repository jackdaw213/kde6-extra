"""Key labels and tooltips for bindings. Pure: no Qt.

Rules, first match wins:
  &trans (display name "Transparent")   "▽"
  &none  (display name "None")          empty label
  hold-tap (both parameters are keys or layers): two lines, hold over tap
  layer behavior (parameter 1 is a layer): "MO raise", "TG adjust"
  "Key Press" with a key: the key label, for example "Esc" or "Ctrl+C"
  other behaviors: the display name, then the parameter values on a second line
The tooltip gives the full description with every parameter.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import model

TRANSPARENT = "Transparent"
NONE_BEHAVIOR = "None"
KEY_PRESS = "Key Press"
TRANSPARENT_LABEL = "▽"

# Short names of the layer behaviors. Other names are shown as they are.
SHORT_LAYER_NAMES: Mapping[str, str] = {
    "Momentary Layer": "MO",
    "Toggle Layer": "TG",
    "To Layer": "TO",
    "Sticky Layer": "SL",
    "Layer-Tap": "LT",
}

_PARAMETER_KINDS = (model.HID_USAGE, model.LAYER_ID)


@dataclass(frozen=True)
class KeyView:
    lines: tuple[str, ...]
    tooltip: str

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def render(
    binding: model.Binding,
    behaviors: Mapping[int, model.Behavior],
    layers: Sequence[model.Layer],
) -> KeyView:
    """The label and the tooltip of one binding."""
    layer_names = {layer.id: layer.name for layer in layers}
    behavior = behaviors.get(binding.behavior_id)
    if behavior is None:
        return KeyView(
            (f"#{binding.behavior_id}",),
            f"Unknown behavior {binding.behavior_id}\nParameters: {binding.param1}, {binding.param2}",
        )
    name = behavior.display_name
    if name == TRANSPARENT:
        return KeyView((TRANSPARENT_LABEL,), "Transparent: the key of the layer below")
    if name == NONE_BEHAVIOR:
        return KeyView((), "None: no key")
    group = behavior.group_for(binding.param1)
    if group is None:
        return KeyView((name,), name)

    kind1 = model.kind_of(group.param1)
    kind2 = model.kind_of(group.param2)
    text1 = model.describe_value(group.param1, binding.param1, layer_names)
    text2 = model.describe_value(group.param2, binding.param2, layer_names)
    label1 = _param_label(group.param1, kind1, "Parameter 1")
    label2 = _param_label(group.param2, kind2, "Parameter 2")

    if kind1 in _PARAMETER_KINDS and kind2 in _PARAMETER_KINDS:
        hold = _layer_head(name, text1) if kind1 == model.LAYER_ID else text1
        lines = tuple(line for line in (hold, text2) if line)
        return KeyView(lines, _tooltip(name, [("Hold", hold), ("Tap", text2)]))

    if kind1 == model.LAYER_ID and kind2 == model.NONE:
        return KeyView((_layer_head(name, text1),), _tooltip(name, [(label1, text1)]))

    if kind1 == model.HID_USAGE and kind2 == model.NONE and name == KEY_PRESS:
        return KeyView((text1,), _tooltip(name, [(label1, text1)]))

    params = [(label, text) for label, text in ((label1, text1), (label2, text2)) if text]
    second = " ".join(text for _, text in params)
    lines = (name, second) if second else (name,)
    return KeyView(lines, _tooltip(name, params))


def _layer_head(behavior_name: str, layer_text: str) -> str:
    return f"{SHORT_LAYER_NAMES.get(behavior_name, behavior_name)} {layer_text}"


def _param_label(descs: Sequence[model.Descriptor], kind: str, default: str) -> str:
    """Name of a parameter. A key or a layer has a useful name in the metadata; a constant does not."""
    if kind in (model.HID_USAGE, model.LAYER_ID, model.RANGE) and descs:
        return next(d.name for d in descs if d.kind == kind)
    return default


def _tooltip(name: str, params: Sequence[tuple[str, str]]) -> str:
    return "\n".join([name] + [f"{label}: {text}" for label, text in params if text])
