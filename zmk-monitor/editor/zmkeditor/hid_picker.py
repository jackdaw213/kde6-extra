"""HID usage picker logic: search, modifier bits and value checks for hidUsage parameters.

Pure: no Qt. The names and the bit layout come from daemon/zmkmon/hid.py.
A usage is a keyboard (page 0x07) or consumer (page 0x0C) usage id. Modifiers sit in bits 24-31.
"""

from dataclasses import dataclass

from zmkmon import hid

# Checkbox order of the editor. The bits match hid.py: LCTRL, LSHIFT, LALT, LGUI, RCTRL, ...
MODIFIERS: tuple[tuple[str, int], ...] = (
    ("Left Ctrl", 0x01),
    ("Left Shift", 0x02),
    ("Left Alt", 0x04),
    ("Left GUI", 0x08),
    ("Right Ctrl", 0x10),
    ("Right Shift", 0x20),
    ("Right Alt", 0x40),
    ("Right GUI", 0x80),
)


@dataclass(frozen=True)
class Usage:
    value: int  # HID parameter without modifiers
    name: str  # ZMK keycode name, for example "ESC"
    label: str  # short text, for example "Esc"


def split_value(value: int) -> tuple[int, int]:
    """Return (usage without modifiers, modifier bits) of a HID parameter."""
    return value & 0x00FFFFFF, (value >> 24) & 0xFF


def compose(usage: int, modifiers: int) -> int:
    """Build a HID parameter from a usage (without modifiers) and modifier bits."""
    return (usage & 0x00FFFFFF) | ((modifiers & 0xFF) << 24)


def usage_error(value: int, keyboard_max: int, consumer_max: int) -> str | None:
    """Why a HID parameter is not allowed, or None. The value 0 means no key and is allowed."""
    if not 0 <= value <= 0xFFFFFFFF:
        return f"{value} is not a 32-bit value"
    if value == 0:
        return None
    fields = hid.split(value)
    if fields.usage == 0:
        return f"0x{value:08X} has no key (usage 0)"
    if fields.page == hid.KEYBOARD_PAGE:
        if fields.usage > keyboard_max:
            return f"keyboard usage 0x{fields.usage:02X} is above the maximum 0x{keyboard_max:02X}"
        return None
    if fields.page == hid.CONSUMER_PAGE:
        if fields.usage > consumer_max:
            return f"consumer usage 0x{fields.usage:03X} is above the maximum 0x{consumer_max:03X}"
        return None
    return f"usage page 0x{fields.page:02X} is not a keyboard or consumer page"


def search(query: str, keyboard_max: int, consumer_max: int) -> tuple[Usage, ...]:
    """Usages that match the query, best match first. An empty query lists every allowed usage.

    Rank: an exact name or label match first, then a prefix match, then a substring match.
    Ties keep the parameter order.
    """
    needle = query.strip().lower()
    ranked: list[tuple[int, int, Usage]] = []
    for entry in hid.entries():
        if usage_error(entry.value, keyboard_max, consumer_max) is not None:
            continue
        rank = _rank(needle, entry.name.lower(), entry.label.lower())
        if rank is None:
            continue
        ranked.append((rank, entry.value, Usage(entry.value, entry.name, entry.label)))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return tuple(item[2] for item in ranked)


def _rank(needle: str, name: str, label: str) -> int | None:
    if not needle:
        return 0
    if needle in (name, label):
        return 0
    if name.startswith(needle) or label.startswith(needle):
        return 1
    if needle in name or needle in label:
        return 2
    return None
