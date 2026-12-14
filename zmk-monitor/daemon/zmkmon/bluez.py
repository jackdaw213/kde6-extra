"""BlueZ side of zmkmond: finds connected ZMK keyboards on the system bus.

The pure parts (ObjectMirror, find_studio_devices, battery_percentage) work on a
plain dict of BlueZ objects, so tests need no bus. BlueZMonitor, GattLink and
GattHostlink use python-dbus; the GLib main loop must be running.
"""

import logging
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import dbus

from .hostlink import HOSTLINK_COMMAND_UUID, HOSTLINK_SERVICE_UUID, HOSTLINK_STATE_UUID

log = logging.getLogger(__name__)

BLUEZ = "org.bluez"
DEVICE_IFACE = "org.bluez.Device1"
SERVICE_IFACE = "org.bluez.GattService1"
CHAR_IFACE = "org.bluez.GattCharacteristic1"
BATTERY_IFACE = "org.bluez.Battery1"
PROPERTIES = "org.freedesktop.DBus.Properties"
OBJECT_MANAGER = "org.freedesktop.DBus.ObjectManager"

STUDIO_SERVICE_UUID = "00000000-0196-6107-c967-c5cfb1c2482a"
STUDIO_CHAR_UUID = "00000001-0196-6107-c967-c5cfb1c2482a"

Objects = dict[str, dict[str, dict[str, Any]]]


@dataclass(frozen=True)
class HostlinkPaths:
    state_path: str
    command_path: str


@dataclass(frozen=True)
class StudioDevice:
    device_path: str
    char_path: str
    address: str
    battery: int | None
    hostlink: HostlinkPaths | None = None


class ObjectMirror:
    """Local copy of the BlueZ object tree, kept up to date by BlueZ signals."""

    def __init__(self, objects: Mapping[Any, Any] | None = None) -> None:
        self.objects: Objects = {}
        for path, interfaces in (objects or {}).items():
            self.add(str(path), interfaces)

    def add(self, path: str, interfaces: Mapping[Any, Any]) -> None:
        entry = self.objects.setdefault(path, {})
        for iface, props in interfaces.items():
            entry[str(iface)] = {str(key): value for key, value in props.items()}

    def remove(self, path: str, interfaces: Iterable[Any]) -> None:
        entry = self.objects.get(path)
        if entry is None:
            return
        for iface in interfaces:
            entry.pop(str(iface), None)
        if not entry:
            del self.objects[path]

    def update(
        self, path: str, iface: str, changed: Mapping[Any, Any], invalidated: Iterable[Any]
    ) -> None:
        entry = self.objects.setdefault(path, {}).setdefault(iface, {})
        for key in invalidated:
            entry.pop(str(key), None)
        for key, value in changed.items():
            entry[str(key)] = value


def battery_percentage(objects: Objects, device_path: str) -> int | None:
    battery = objects.get(device_path, {}).get(BATTERY_IFACE)
    if battery is None or "Percentage" not in battery:
        return None
    return int(battery["Percentage"])


def find_studio_devices(objects: Objects) -> list[StudioDevice]:
    """Connected, services-resolved devices that expose the Studio characteristic."""
    found: list[StudioDevice] = []
    for path in sorted(objects):
        device = objects[path].get(DEVICE_IFACE)
        if device is None or not device.get("Connected") or not device.get("ServicesResolved"):
            continue
        studio = _char_paths(objects, path, STUDIO_SERVICE_UUID, (STUDIO_CHAR_UUID,))
        if studio is None:
            continue
        address = str(device.get("Address", ""))
        hostlink = _hostlink_paths(objects, path)
        found.append(
            StudioDevice(path, studio[0], address, battery_percentage(objects, path), hostlink)
        )
    return found


def _hostlink_paths(objects: Objects, device_path: str) -> HostlinkPaths | None:
    """The hostlink feed, or None for firmware without it (the service or one characteristic is missing)."""
    chars = _char_paths(
        objects, device_path, HOSTLINK_SERVICE_UUID, (HOSTLINK_STATE_UUID, HOSTLINK_COMMAND_UUID)
    )
    if chars is None:
        return None
    return HostlinkPaths(state_path=chars[0], command_path=chars[1])


def _char_paths(
    objects: Objects, device_path: str, service_uuid: str, char_uuids: tuple[str, ...]
) -> tuple[str, ...] | None:
    """Paths of the wanted characteristics (same order as char_uuids) in the first service
    of the device that has all of them. None when no such service exists."""
    prefix = device_path + "/"
    for service_path in sorted(p for p in objects if p.startswith(prefix)):
        service = objects[service_path].get(SERVICE_IFACE)
        if service is None or _uuid(service) != service_uuid:
            continue
        found: dict[str, str] = {}
        for char_path in sorted(objects):
            if not char_path.startswith(service_path + "/"):
                continue
            char = objects[char_path].get(CHAR_IFACE)
            if char is None:
                continue
            uuid = _uuid(char)
            if uuid in char_uuids and uuid not in found:
                found[uuid] = char_path
        if all(uuid in found for uuid in char_uuids):
            return tuple(found[uuid] for uuid in char_uuids)
    return None


def _uuid(props: Mapping[str, Any]) -> str:
    return str(props.get("UUID", "")).lower()


class SerialWriter:
    """Sends writes to one GATT characteristic, one at a time.

    BlueZ answers org.bluez.Error.InProgress to a write that starts while another write on the same
    characteristic is still pending. So the next write waits for the answer of the one in flight.
    A write that fails goes to on_error, and the queue goes on. Pure: the bus call is the write
    callable, which gets (data, on_done, on_error).
    """

    def __init__(
        self,
        write: Callable[[bytes, Callable[[], None], Callable[[Exception], None]], None],
        *,
        on_error: Callable[[Exception], None],
    ) -> None:
        self._write = write
        self._on_error = on_error
        self._queue: deque[bytes] = deque()
        self._busy = False

    @property
    def pending(self) -> int:
        """The writes that have no answer yet: the one in flight and the queued ones."""
        return len(self._queue) + (1 if self._busy else 0)

    def send(self, data: bytes) -> None:
        self._queue.append(data)
        if not self._busy:
            self._start_next()

    def _start_next(self) -> None:
        data = self._queue.popleft()
        self._busy = True
        try:
            self._write(data, self._finished, self._failed)
        except Exception as exc:  # the bus refused the call itself
            self._failed(exc)

    def _finished(self) -> None:
        self._busy = False
        if self._queue:
            self._start_next()

    def _failed(self, exc: Exception) -> None:
        self._on_error(exc)
        self._finished()


class GattHostlink:
    """The hostlink feed of one keyboard: STATE (read, notify) and COMMAND (write).

    start() reads STATE once, then enables notifications. Values go to on_state.
    Implements session.HostlinkChannel.
    """

    def __init__(self, bus: dbus.Bus, paths: HostlinkPaths) -> None:
        self.state_path = paths.state_path
        self.command_path = paths.command_path
        self.up = False
        self.on_state: Callable[[bytes], None] | None = None
        self._state = dbus.Interface(bus.get_object(BLUEZ, paths.state_path), CHAR_IFACE)
        self._command = dbus.Interface(bus.get_object(BLUEZ, paths.command_path), CHAR_IFACE)
        self._command_writer = SerialWriter(self._write_command, on_error=_log_write_error)

    def start(
        self,
        on_started: Callable[["GattHostlink"], None],
        on_failed: Callable[["GattHostlink"], None],
    ) -> None:
        """Answers arrive on the GLib loop."""

        def failed(exc: Exception) -> None:
            log.warning("hostlink feed is not available: %s", exc)
            on_failed(self)

        def read_done(value: Any) -> None:
            self.deliver(bytes(value))
            self._state.StartNotify(
                reply_handler=lambda: self._notify_started(on_started), error_handler=failed
            )

        self._state.ReadValue(
            dbus.Dictionary({}, signature="sv"), reply_handler=read_done, error_handler=failed
        )

    def _notify_started(self, on_started: Callable[["GattHostlink"], None]) -> None:
        self.up = True
        on_started(self)

    def deliver(self, value: bytes) -> None:
        if self.on_state is not None:
            self.on_state(value)

    def write_command(self, data: bytes) -> None:
        self._command_writer.send(data)

    def _write_command(
        self, data: bytes, on_done: Callable[[], None], on_error: Callable[[Exception], None]
    ) -> None:
        self._command.WriteValue(
            dbus.Array(data, signature="y"),
            {"type": "request"},
            reply_handler=lambda *_: on_done(),
            error_handler=on_error,
        )


class GattLink:
    """One keyboard: the Studio characteristic and, when the firmware has it, the hostlink feed.

    Implements session.KeyboardLink.
    """

    def __init__(self, bus: dbus.Bus, device: StudioDevice) -> None:
        self.device_path = device.device_path
        self.char_path = device.char_path
        self.address = device.address
        self.battery = device.battery
        self.hostlink_paths = device.hostlink
        self.up = False
        self.on_value: Callable[[bytes], None] | None = None
        self.hostlink: GattHostlink | None = (
            GattHostlink(bus, device.hostlink) if device.hostlink is not None else None
        )
        self._char = dbus.Interface(bus.get_object(BLUEZ, device.char_path), CHAR_IFACE)
        self._writer = SerialWriter(self._write_value, on_error=_log_write_error)

    def start(
        self, on_started: Callable[["GattLink"], None], on_failed: Callable[["GattLink"], None]
    ) -> None:
        """Enable notifications. Answers arrive on the GLib loop."""

        def failed(exc: Exception) -> None:
            log.warning("StartNotify failed for %s: %s", self.address, exc)
            on_failed(self)

        self._char.StartNotify(reply_handler=lambda: on_started(self), error_handler=failed)

    def send(self, data: bytes) -> None:
        self._writer.send(data)

    def _write_value(
        self, data: bytes, on_done: Callable[[], None], on_error: Callable[[Exception], None]
    ) -> None:
        self._char.WriteValue(
            dbus.Array(data, signature="y"),
            {"type": "request"},
            reply_handler=lambda *_: on_done(),
            error_handler=on_error,
        )

    def owns_char(self, char_path: str) -> bool:
        if char_path == self.char_path:
            return True
        return self.hostlink is not None and char_path == self.hostlink.state_path

    def matches(self, device: StudioDevice) -> bool:
        return device.char_path == self.char_path and device.hostlink == self.hostlink_paths

    def deliver(self, char_path: str, value: bytes) -> None:
        if char_path == self.char_path:
            if self.on_value is not None:
                self.on_value(value)
        elif self.hostlink is not None and char_path == self.hostlink.state_path:
            self.hostlink.deliver(value)


def _log_write_error(exc: Exception) -> None:
    log.warning("write to keyboard failed: %s", exc)


class LinkListener(Protocol):
    def link_up(self, link: GattLink) -> None: ...

    def link_down(self, link: GattLink) -> None: ...

    def battery_changed(self, link: GattLink, percent: int | None) -> None: ...


class BlueZMonitor:
    """Watches BlueZ and keeps one GattLink per ready keyboard."""

    def __init__(self, bus: dbus.Bus, listener: LinkListener) -> None:
        self._bus = bus
        self._listener = listener
        self._mirror = ObjectMirror()
        self._links: dict[str, GattLink] = {}  # keyed by device path

    def start(self) -> None:
        manager = dbus.Interface(self._bus.get_object(BLUEZ, "/"), OBJECT_MANAGER)
        self._mirror = ObjectMirror(manager.GetManagedObjects())
        self._bus.add_signal_receiver(
            self._on_properties, "PropertiesChanged", PROPERTIES, BLUEZ, None, path_keyword="path"
        )
        self._bus.add_signal_receiver(
            self._on_interfaces_added, "InterfacesAdded", OBJECT_MANAGER, BLUEZ, None
        )
        self._bus.add_signal_receiver(
            self._on_interfaces_removed, "InterfacesRemoved", OBJECT_MANAGER, BLUEZ, None
        )
        self._evaluate()

    def _on_interfaces_added(self, path: Any, interfaces: Mapping[Any, Any]) -> None:
        self._mirror.add(str(path), interfaces)
        self._evaluate()

    def _on_interfaces_removed(self, path: Any, interfaces: Iterable[Any]) -> None:
        self._mirror.remove(str(path), interfaces)
        self._evaluate()

    def _on_properties(self, interface: Any, changed: Mapping[Any, Any], invalidated: Any, path: Any) -> None:
        path = str(path)
        interface = str(interface)
        if interface == CHAR_IFACE and "Value" in changed:
            link = self._link_for_char(path)
            if link is not None:
                link.deliver(path, bytes(changed["Value"]))
            return
        self._mirror.update(path, interface, changed, invalidated)
        if interface in (DEVICE_IFACE, SERVICE_IFACE, CHAR_IFACE, BATTERY_IFACE):
            self._evaluate()

    def _link_for_char(self, char_path: str) -> GattLink | None:
        for link in self._links.values():
            if link.owns_char(char_path):
                return link
        return None

    def _evaluate(self) -> None:
        wanted = {dev.device_path: dev for dev in find_studio_devices(self._mirror.objects)}
        for path, link in list(self._links.items()):
            current = wanted.get(path)
            if current is not None and link.matches(current):
                continue
            del self._links[path]
            if link.up:
                link.up = False
                self._listener.link_down(link)
        for path, device in wanted.items():
            if path not in self._links:
                link = GattLink(self._bus, device)
                self._links[path] = link
                link.start(self._link_started, self._link_failed)
        for link in list(self._links.values()):
            if link.up:
                self._sync_battery(link)

    def _link_started(self, link: GattLink) -> None:
        if self._links.get(link.device_path) is not link:
            return  # the device went away while notifications were starting
        link.up = True
        link.battery = battery_percentage(self._mirror.objects, link.device_path)
        self._listener.link_up(link)

    def _link_failed(self, link: GattLink) -> None:
        if self._links.get(link.device_path) is link:
            del self._links[link.device_path]

    def _sync_battery(self, link: GattLink) -> None:
        percent = battery_percentage(self._mirror.objects, link.device_path)
        if percent != link.battery:
            link.battery = percent
            self._listener.battery_changed(link, percent)
