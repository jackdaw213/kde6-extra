"""Test doubles: a manual scheduler and a fake keyboard that speaks the Studio wire format.

FakeKeyboard is a link (it has address, battery, on_value and send), so it can be
passed to DeviceSession or DeviceManager. Responses wait in a queue until pump()
runs. Nothing is delivered re-entrantly inside send().
"""

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from zmkmon import messages as m
from zmkmon.framing import FrameDecoder, encode_frame
from zmkmon.proto import decode, encode


class FakeScheduler:
    def __init__(self) -> None:
        self._timers: list[_Timer] = []

    def call_later(self, delay: float, fn: Callable[[], None]) -> Callable[[], None]:
        timer = _Timer(delay, fn)
        self._timers.append(timer)
        return timer.cancel

    def live_delays(self) -> list[float]:
        return [t.delay for t in self._timers if t.live]

    def fire_all(self) -> None:
        """Run every live timer once. This is the time passing with no answer."""
        for timer in list(self._timers):
            if timer.live:
                timer.live = False
                timer.fn()


@dataclass(eq=False)
class _Timer:
    delay: float
    fn: Callable[[], None]
    live: bool = True

    def cancel(self) -> None:
        self.live = False


def _binding_rows(count: int, seed: int) -> list[m.BehaviorBinding]:
    return [m.BehaviorBinding(behavior_id=1, param1=seed + i, param2=0) for i in range(count)]


def _key_press() -> m.GetBehaviorDetailsResponse:
    return m.GetBehaviorDetailsResponse(
        id=1,
        display_name="Key Press",
        metadata=[
            m.BehaviorBindingParametersSet(
                param1=[
                    m.BehaviorParameterValueDescription(
                        name="Usage",
                        hid_usage=m.BehaviorParameterHidUsage(keyboard_max=0xE7, consumer_max=0x2AC),
                    )
                ],
            )
        ],
    )


def _momentary_layer() -> m.GetBehaviorDetailsResponse:
    return m.GetBehaviorDetailsResponse(
        id=2,
        display_name="Momentary Layer",
        metadata=[
            m.BehaviorBindingParametersSet(
                param1=[
                    m.BehaviorParameterValueDescription(
                        name="Layer", layer_id=m.BehaviorParameterLayerId()
                    )
                ],
                param2=[
                    m.BehaviorParameterValueDescription(
                        name="Timeout",
                        range=m.BehaviorParameterValueDescriptionRange(min=0, max=1000),
                    ),
                    m.BehaviorParameterValueDescription(name="Unused", nil=m.BehaviorParameterNil()),
                    m.BehaviorParameterValueDescription(name="Mode", constant=1),
                ],
            )
        ],
    )


def state_bytes(*, layer_index: int = 0, active_mask: int = 1, central: int = 43, peripheral: int = 40) -> bytes:
    """A STATE value of the hostlink feed, built from the firmware layout (version 1)."""
    return bytes([1, layer_index, *active_mask.to_bytes(4, "little"), central, peripheral])


def state_v2_bytes(
    *,
    layer_index: int = 0,
    active_mask: int = 1,
    central: int = 43,
    peripheral: int = 40,
    active_profile: int = 0,
    profile_count: int = 4,
    paired: int = 0b0001,
    connected: int = 0b0001,
    transport: int = 2,
    usb_powered: bool = False,
    usb_ready: bool = False,
) -> bytes:
    """A STATE value of the hostlink feed, built from the firmware layout (version 2, 13 bytes)."""
    flags = transport | (4 if usb_powered else 0) | (8 if usb_ready else 0)
    return bytes(
        [
            2,
            layer_index,
            *active_mask.to_bytes(4, "little"),
            central,
            peripheral,
            active_profile,
            profile_count,
            paired,
            connected,
            flags,
        ]
    )


class FakeHostlink:
    """The hostlink feed of a fake keyboard. start() delivers the first STATE, like the BlueZ ReadValue."""

    def __init__(self, first_state: bytes | None = None, *, fail: bool = False) -> None:
        self.up = False
        self.on_state: Callable[[bytes], None] | None = None
        self.first_state = first_state
        self.fail = fail
        self.writes: list[bytes] = []

    def start(
        self,
        on_started: Callable[["FakeHostlink"], None],
        on_failed: Callable[["FakeHostlink"], None],
    ) -> None:
        if self.fail:
            on_failed(self)
            return
        if self.first_state is not None:
            self.push(self.first_state)
        self.up = True
        on_started(self)

    def push(self, value: bytes) -> None:
        """A notification (or the first read) with this STATE value."""
        if self.on_state is not None:
            self.on_state(value)

    def write_command(self, data: bytes) -> None:
        self.writes.append(data)


@dataclass
class FakeProcess:
    pid: int
    ppid: int = 1
    comm: str = ""
    argv: list[str] = field(default_factory=list)
    environ: dict[str, str] = field(default_factory=dict)
    readable: bool = True


class FakeProc:
    """A fake /proc. A pid that is not in the tree, or marked unreadable, raises OSError."""

    def __init__(self, processes: list[FakeProcess]) -> None:
        self._processes = {process.pid: process for process in processes}

    def _get(self, pid: int) -> FakeProcess:
        process = self._processes.get(pid)
        if process is None:
            raise FileNotFoundError(f"/proc/{pid} does not exist")
        if not process.readable:
            raise PermissionError(f"/proc/{pid} is not readable")
        return process

    def environ(self, pid: int) -> Mapping[str, str]:
        return dict(self._get(pid).environ)

    def comm(self, pid: int) -> str:
        return self._get(pid).comm

    def cmdline(self, pid: int) -> list[str]:
        return list(self._get(pid).argv)

    def ppid(self, pid: int) -> int:
        return self._get(pid).ppid


class FakeKeyboard:
    def __init__(self, *, address: str = "EA:C8:C7:1D:29:35") -> None:
        self.address = address
        self.battery: int | None = 43
        self.on_value: Callable[[bytes], None] | None = None
        self.hostlink: FakeHostlink | None = None  # None: firmware without the feed
        self.name = "Sofle"
        self.serial = bytes([1, 2, 3])
        self.locked = False
        self.unsaved = False
        self.keymap = m.Keymap(
            layers=[
                m.Layer(id=0, name="default", bindings=_binding_rows(6, 4)),
                m.Layer(id=1, name="lower", bindings=_binding_rows(3, 10)),
                m.Layer(id=2, name="raise", bindings=_binding_rows(2, 20)),
                m.Layer(id=3, name="adjust", bindings=_binding_rows(1, 30)),
            ],
            available_layers=8,
            max_layer_name_length=20,
        )
        self.layouts = m.PhysicalLayouts(
            active_layout_index=0,
            layouts=[
                m.PhysicalLayout(
                    name="Sofle",
                    keys=[
                        m.KeyPhysicalAttrs(width=100, height=100, x=0, y=0),
                        m.KeyPhysicalAttrs(width=100, height=100, x=100, y=0, r=-450, rx=10, ry=20),
                    ],
                )
            ],
        )
        self.behaviors = {1: _key_press(), 2: _momentary_layer()}
        self.has_combos = True  # False: firmware without the combos subsystem (answers RPC_NOT_FOUND)
        self.max_combos = 64
        self.max_keys_per_combo = 4
        self.combos: dict[int, m.Combo] = {}
        self.saved_combos: dict[int, m.Combo] = {}
        self.combos_unsaved = False
        self.refuse_keymap_save = False  # True: save_changes of the keymap answers GENERIC
        self.device_info_refused: m.ErrorCondition | None = None  # set: get_device_info answers this error
        self.requests: list[m.StudioRequest] = []
        self._decoder = FrameDecoder()
        self._queue: list[bytes] = []

    def send(self, data: bytes) -> None:
        for payload in self._decoder.feed(data):
            request = decode(m.StudioRequest, payload)
            self.requests.append(request)
            self._queue.append(encode_frame(encode(self._answer(request))))

    def pump(self) -> None:
        """Deliver every queued frame to on_value, including frames queued meanwhile."""
        while self._queue:
            chunk = self._queue.pop(0)
            if self.on_value is not None:
                self.on_value(chunk)

    def notify(self, notification: m.StudioNotification) -> None:
        self._queue.append(encode_frame(encode(m.StudioResponse(notification=notification))))

    def count(self, subsystem: str, field: str) -> int:
        total = 0
        for request in self.requests:
            part = getattr(request, subsystem)
            if part is not None and getattr(part, field) not in (None, False):
                total += 1
        return total

    # --- answers -------------------------------------------------------------

    def _answer(self, req: m.StudioRequest) -> m.StudioResponse:
        rid = req.request_id
        if req.core is not None:
            return self._core(rid, req.core)
        if req.behaviors is not None:
            return self._behaviors(rid, req.behaviors)
        if req.keymap is not None:
            return self._keymap(rid, req.keymap)
        if req.combos is not None:
            return self._combos(rid, req.combos)
        raise AssertionError("request without a subsystem")

    def _core(self, rid: int, req: m.CoreRequest) -> m.StudioResponse:
        if req.get_device_info:
            if self.device_info_refused is not None:
                return _meta_error(rid, self.device_info_refused)
            info = m.GetDeviceInfoResponse(name=self.name, serial_number=self.serial)
            return _reply(rid, core=m.CoreResponse(get_device_info=info))
        if req.get_lock_state:
            state = m.LockState.LOCKED if self.locked else m.LockState.UNLOCKED
            return _reply(rid, core=m.CoreResponse(get_lock_state=state))
        raise AssertionError(f"core request not faked: {req}")

    def _behaviors(self, rid: int, req: m.BehaviorsRequest) -> m.StudioResponse:
        if req.list_all_behaviors:
            ids = m.ListAllBehaviorsResponse(behaviors=sorted(self.behaviors))
            return _reply(rid, behaviors=m.BehaviorsResponse(list_all_behaviors=ids))
        if req.get_behavior_details is not None:
            detail = self.behaviors[req.get_behavior_details.behavior_id]
            return _reply(rid, behaviors=m.BehaviorsResponse(get_behavior_details=detail))
        raise AssertionError(f"behaviors request not faked: {req}")

    def _keymap(self, rid: int, req: m.KeymapRequest) -> m.StudioResponse:
        if req.get_keymap:
            return _reply(rid, keymap=m.KeymapResponse(get_keymap=self.keymap))
        if req.get_physical_layouts:
            return _reply(rid, keymap=m.KeymapResponse(get_physical_layouts=self.layouts))
        if req.check_unsaved_changes:
            return _reply(rid, keymap=m.KeymapResponse(check_unsaved_changes=self.unsaved))
        if req.save_changes:
            if self.refuse_keymap_save:
                refused = m.SaveChangesResponse(err=m.SaveChangesErrorCode.GENERIC)
                return _reply(rid, keymap=m.KeymapResponse(save_changes=refused))
            self.unsaved = False
            return _reply(rid, keymap=m.KeymapResponse(save_changes=m.SaveChangesResponse(ok=True)))
        if req.discard_changes:
            self.unsaved = False
            return _reply(rid, keymap=m.KeymapResponse(discard_changes=True))
        if req.set_layer_binding is not None:
            if self.locked:
                return _meta_error(rid, m.ErrorCondition.UNLOCK_REQUIRED)
            change = req.set_layer_binding
            layer = self._layer(change.layer_id)
            layer.bindings[change.key_position] = change.binding
            self.unsaved = True
            result = m.KeymapResponse(set_layer_binding=m.SetLayerBindingResult.OK)
            return _reply(rid, keymap=result)
        if req.set_layer_props is not None:
            if self.locked:
                return _meta_error(rid, m.ErrorCondition.UNLOCK_REQUIRED)
            change = req.set_layer_props
            self._layer(change.layer_id).name = change.name
            self.unsaved = True
            return _reply(rid, keymap=m.KeymapResponse(set_layer_props=m.SetLayerPropsResult.OK))
        if req.add_layer is not None:
            layer = m.Layer(id=len(self.keymap.layers), name="", bindings=[])
            self.keymap.layers.append(layer)
            details = m.AddLayerResponseDetails(index=len(self.keymap.layers) - 1, layer=layer)
            return _reply(rid, keymap=m.KeymapResponse(add_layer=m.AddLayerResponse(ok=details)))
        if req.remove_layer is not None:
            del self.keymap.layers[req.remove_layer.layer_index]
            ok = m.RemoveLayerResponse(ok=m.RemoveLayerOk())
            return _reply(rid, keymap=m.KeymapResponse(remove_layer=ok))
        raise AssertionError(f"keymap request not faked: {req}")

    def _layer(self, layer_id: int) -> m.Layer:
        for layer in self.keymap.layers:
            if layer.id == layer_id:
                return layer
        raise AssertionError(f"no layer {layer_id}")

    def _combos(self, rid: int, req: m.CombosRequest) -> m.StudioResponse:
        if not self.has_combos:
            return _meta_error(rid, m.ErrorCondition.RPC_NOT_FOUND)
        if req.get_combos:
            entries = [m.ComboEntry(index=i, combo=self.combos[i]) for i in sorted(self.combos)]
            value = m.Combos(
                combos=entries,
                max_combos=self.max_combos,
                max_keys_per_combo=self.max_keys_per_combo,
            )
            return _reply(rid, combos=m.CombosResponse(get_combos=value))
        if req.check_unsaved_changes:
            return _reply(rid, combos=m.CombosResponse(check_unsaved_changes=self.combos_unsaved))
        if req.save_changes:
            self.saved_combos = copy.deepcopy(self.combos)
            self.combos_unsaved = False
            saved = m.CombosSaveChangesResponse(ok=True)
            return _reply(rid, combos=m.CombosResponse(save_changes=saved))
        if req.discard_changes:
            self.combos = copy.deepcopy(self.saved_combos)
            self.combos_unsaved = False
            return _reply(rid, combos=m.CombosResponse(discard_changes=True))
        if self.locked and (req.set_combo or req.add_combo or req.remove_combo):
            return _meta_error(rid, m.ErrorCondition.UNLOCK_REQUIRED)
        if req.set_combo is not None:
            change = req.set_combo
            result = self._store_combo(change.index, change.combo)
            return _reply(rid, combos=m.CombosResponse(set_combo=result))
        if req.add_combo is not None:
            return _reply(rid, combos=m.CombosResponse(add_combo=self._add_combo(req.add_combo.combo)))
        if req.remove_combo is not None:
            index = req.remove_combo.index
            if index not in self.combos:
                err = m.RemoveComboResponse(err=m.RemoveComboErrorCode.INVALID_INDEX)
            else:
                del self.combos[index]
                self.combos_unsaved = True
                err = m.RemoveComboResponse(ok=m.RemoveComboOk())
            return _reply(rid, combos=m.CombosResponse(remove_combo=err))
        raise AssertionError(f"combos request not faked: {req}")

    def _store_combo(self, index: int, combo: m.Combo | None) -> m.SetComboResult:
        combo = combo if combo is not None else m.Combo()
        if index >= self.max_combos:
            return m.SetComboResult.INVALID_LOCATION
        if len(combo.key_positions) > self.max_keys_per_combo:
            return m.SetComboResult.INVALID_PARAMETERS
        self.combos[index] = combo
        self.combos_unsaved = True
        return m.SetComboResult.OK

    def _add_combo(self, combo: m.Combo | None) -> m.AddComboResponse:
        combo = combo if combo is not None else m.Combo()
        free = [i for i in range(self.max_combos) if i not in self.combos]
        if len(combo.key_positions) > self.max_keys_per_combo:
            return m.AddComboResponse(err=m.AddComboErrorCode.INVALID_PARAMETERS)
        if not free:
            return m.AddComboResponse(err=m.AddComboErrorCode.NO_SPACE)
        self._store_combo(free[0], combo)
        details = m.AddComboResponseDetails(index=free[0], combo=combo)
        return m.AddComboResponse(ok=details)


def _reply(rid: int, **part: Any) -> m.StudioResponse:
    return m.StudioResponse(request_response=m.RequestResponse(request_id=rid, **part))


def _meta_error(rid: int, condition: m.ErrorCondition) -> m.StudioResponse:
    meta = m.MetaResponse(simple_error=condition)
    return m.StudioResponse(request_response=m.RequestResponse(request_id=rid, meta=meta))


def settle(keyboard: FakeKeyboard, future: Any) -> Any:
    """Deliver queued frames, then return the future's result (or raise its error)."""
    keyboard.pump()
    if not future.done():
        raise AssertionError("request did not finish after pump()")
    return future.result()
