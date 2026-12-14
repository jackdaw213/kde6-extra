"""Firmware hostlink feed: the codec for the GATT service of the zmk-hostlink ZMK module.

Pure code, no D-Bus. bluez.py finds the characteristics and session.py feeds the bytes in.

  Service  87150000-e023-4257-a933-bd35e7b3ca74 (same keyboard as the Studio service)
  STATE    read + notify. The first byte is the format version. Two formats are accepted:
           version 1, 8 bytes (older firmware, no BLE or output data):
             [0] version = 1
             [1] index of the highest active layer (position in the keymap)
             [2..5] uint32 little endian: bit n set = layer with id n is active
             [6] central (left) battery percent, 255 = unknown
             [7] peripheral (right) battery percent, 255 = unknown
           version 2, 13 bytes: the version 1 bytes 0..7 (same meaning), then
             [8] active BLE profile, 0-based (the N of BT_SEL N), 255 = unknown
             [9] BLE profile count N, 0..8
             [10] paired mask: bit i = profile i has a bonded host. Bits >= N are 0
             [11] connected mask: bit i = profile i has a live connection. Bits >= N are 0
             [12] output flags: bits 0-1 = selected transport (0 none, 1 USB, 2 BLE),
                  bit 2 = USB powered (the cable gives power), bit 3 = USB HID ready
                  (a USB host enumerated the keyboard), bits 4-7 are 0
           A value that breaks one of these rules (a bit above N, an active profile not below N,
           a transport 3, a reserved bit set) raises HostlinkError. The caller keeps the last good value.
  COMMAND  write with response, 2 bytes: [op, layer_id]
           op 1 = activate, 2 = deactivate, 3 = to-layer. layer_id is the Studio layer id.
"""

from dataclasses import dataclass
from enum import Enum, IntEnum

HOSTLINK_SERVICE_UUID = "87150000-e023-4257-a933-bd35e7b3ca74"
HOSTLINK_STATE_UUID = "87150001-e023-4257-a933-bd35e7b3ca74"
HOSTLINK_COMMAND_UUID = "87150002-e023-4257-a933-bd35e7b3ca74"

STATE_VERSION_1 = 1
STATE_VERSION_2 = 2
STATE_LENGTHS = {STATE_VERSION_1: 8, STATE_VERSION_2: 13}
UNKNOWN_BYTE = 255  # active BLE profile byte: unknown
MAX_BATTERY = 100
MASK_BITS = 32
MAX_PROFILES = 8
MAX_COMMAND_LAYER = 255  # the COMMAND frame stores the layer id in one byte

FLAG_USB_POWERED = 1 << 2
FLAG_USB_READY = 1 << 3
FLAG_TRANSPORT_MASK = 0b11
FLAG_RESERVED_MASK = 0xF0


class CommandOp(IntEnum):
    ACTIVATE = 1
    DEACTIVATE = 2
    TO_LAYER = 3


class Transport(Enum):
    """The output the keyboard sends its keys to. Values are the JSON names."""

    NONE = "none"
    USB = "usb"
    BLE = "ble"


_TRANSPORT_BY_CODE = {0: Transport.NONE, 1: Transport.USB, 2: Transport.BLE}


class HostlinkError(ValueError):
    """A STATE value or a command argument that the feed does not accept."""


@dataclass(frozen=True)
class BleProfile:
    index: int  # 0-based, the N of BT_SEL N
    paired: bool  # a bonded host is stored in this profile
    connected: bool  # a live BLE connection is open now
    active: bool  # this is the selected profile


@dataclass(frozen=True)
class BleProfiles:
    """Version 2 only. One entry per profile, index 0 to count-1."""

    active: int | None  # None: the firmware does not know the selected profile
    profiles: tuple[BleProfile, ...]

    @property
    def count(self) -> int:
        return len(self.profiles)


@dataclass(frozen=True)
class Output:
    """Version 2 only."""

    transport: Transport
    usb_powered: bool
    usb_ready: bool


@dataclass(frozen=True)
class HostState:
    layer_index: int
    active_mask: int
    central: int | None
    peripheral: int | None
    bluetooth: BleProfiles | None = None  # None for version 1
    output: Output | None = None  # None for version 1

    @property
    def active_ids(self) -> frozenset[int]:
        return frozenset(bit for bit in range(MASK_BITS) if self.active_mask >> bit & 1)


def battery_percent(raw: int) -> int | None:
    """0..100 is a percent. 255 (unknown) and any other value above 100 give None."""
    return raw if raw <= MAX_BATTERY else None


def parse_state(data: bytes) -> HostState:
    if not data:
        raise HostlinkError("STATE is empty")
    version = data[0]
    length = STATE_LENGTHS.get(version)
    if length is None:
        raise HostlinkError(f"STATE version {version} is not supported (expected 1 or 2)")
    if len(data) != length:
        raise HostlinkError(f"STATE version {version} has {len(data)} bytes, expected {length}")
    layer_index = data[1]
    active_mask = int.from_bytes(data[2:6], "little")
    central = battery_percent(data[6])
    peripheral = battery_percent(data[7])
    if version == STATE_VERSION_1:
        return HostState(layer_index, active_mask, central, peripheral)
    return HostState(
        layer_index,
        active_mask,
        central,
        peripheral,
        bluetooth=_parse_bluetooth(data[8], data[9], data[10], data[11]),
        output=_parse_output(data[12]),
    )


def _parse_bluetooth(active: int, count: int, paired: int, connected: int) -> BleProfiles:
    if count > MAX_PROFILES:
        raise HostlinkError(f"BLE profile count {count} is more than {MAX_PROFILES}")
    above_count = ~((1 << count) - 1)
    if paired & above_count or connected & above_count:
        raise HostlinkError(
            f"BLE masks paired={paired:#04x} connected={connected:#04x} have a bit above {count} profiles"
        )
    if active == UNKNOWN_BYTE:
        selected = None
    elif active < count:
        selected = active
    else:
        raise HostlinkError(f"active BLE profile {active} is not below the profile count {count}")
    profiles = tuple(
        BleProfile(
            index=index,
            paired=bool(paired >> index & 1),
            connected=bool(connected >> index & 1),
            active=index == selected,
        )
        for index in range(count)
    )
    return BleProfiles(active=selected, profiles=profiles)


def _parse_output(flags: int) -> Output:
    if flags & FLAG_RESERVED_MASK:
        raise HostlinkError(f"output flags {flags:#04x} set a reserved bit (4-7)")
    code = flags & FLAG_TRANSPORT_MASK
    if code not in _TRANSPORT_BY_CODE:
        raise HostlinkError(f"output transport {code} is not 0 (none), 1 (USB) or 2 (BLE)")
    return Output(
        transport=_TRANSPORT_BY_CODE[code],
        usb_powered=bool(flags & FLAG_USB_POWERED),
        usb_ready=bool(flags & FLAG_USB_READY),
    )


def encode_command(op: int, layer_id: int) -> bytes:
    try:
        command = CommandOp(op)
    except ValueError:
        raise HostlinkError(f"command {op} is not 1 (activate), 2 (deactivate) or 3 (to-layer)") from None
    if isinstance(layer_id, bool) or not 0 <= layer_id <= MAX_COMMAND_LAYER:
        raise HostlinkError(f"layer id {layer_id} does not fit the command (0..{MAX_COMMAND_LAYER})")
    return bytes([command.value, layer_id])
