"""Firmware hostlink feed: the codec for the GATT service of the zmk-hostlink ZMK module.

Pure code, no D-Bus. bluez.py finds the characteristics and session.py feeds the bytes in.

  Service  87150000-e023-4257-a933-bd35e7b3ca74 (same keyboard as the Studio service)
  STATE    read + notify, 8 bytes:
           [0] version = 1
           [1] index of the highest active layer (position in the keymap)
           [2..5] uint32 little endian: bit n set = layer with id n is active
           [6] central (left) battery percent, 255 = unknown
           [7] peripheral (right) battery percent, 255 = unknown
  COMMAND  write with response, 2 bytes: [op, layer_id]
           op 1 = activate, 2 = deactivate, 3 = to-layer. layer_id is the Studio layer id.
"""

from dataclasses import dataclass
from enum import IntEnum

HOSTLINK_SERVICE_UUID = "87150000-e023-4257-a933-bd35e7b3ca74"
HOSTLINK_STATE_UUID = "87150001-e023-4257-a933-bd35e7b3ca74"
HOSTLINK_COMMAND_UUID = "87150002-e023-4257-a933-bd35e7b3ca74"

STATE_VERSION = 1
STATE_LENGTH = 8
UNKNOWN_BATTERY = 255
MAX_BATTERY = 100
MASK_BITS = 32
MAX_COMMAND_LAYER = 255  # the COMMAND frame stores the layer id in one byte


class CommandOp(IntEnum):
    ACTIVATE = 1
    DEACTIVATE = 2
    TO_LAYER = 3


class HostlinkError(ValueError):
    """A STATE value or a command argument that the feed does not accept."""


@dataclass(frozen=True)
class HostState:
    layer_index: int
    active_mask: int
    central: int | None
    peripheral: int | None

    @property
    def active_ids(self) -> frozenset[int]:
        return frozenset(bit for bit in range(MASK_BITS) if self.active_mask >> bit & 1)


def battery_percent(raw: int) -> int | None:
    """0..100 is a percent. 255 (unknown) and any other value above 100 give None."""
    return raw if raw <= MAX_BATTERY else None


def parse_state(data: bytes) -> HostState:
    if len(data) != STATE_LENGTH:
        raise HostlinkError(f"STATE has {len(data)} bytes, expected {STATE_LENGTH}")
    if data[0] != STATE_VERSION:
        raise HostlinkError(f"STATE version {data[0]} is not supported (expected {STATE_VERSION})")
    return HostState(
        layer_index=data[1],
        active_mask=int.from_bytes(data[2:6], "little"),
        central=battery_percent(data[6]),
        peripheral=battery_percent(data[7]),
    )


def encode_command(op: int, layer_id: int) -> bytes:
    try:
        command = CommandOp(op)
    except ValueError:
        raise HostlinkError(f"command {op} is not 1 (activate), 2 (deactivate) or 3 (to-layer)") from None
    if isinstance(layer_id, bool) or not 0 <= layer_id <= MAX_COMMAND_LAYER:
        raise HostlinkError(f"layer id {layer_id} does not fit the command (0..{MAX_COMMAND_LAYER})")
    return bytes([command.value, layer_id])
