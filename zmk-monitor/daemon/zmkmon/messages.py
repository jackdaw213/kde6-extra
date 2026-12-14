"""ZMK Studio message classes (schema: docs/proto/upstream/*.proto, docs/proto/fork/*.proto).

Names and field numbers follow the .proto files. Oneof members and message
fields default to None. Scalars default to their proto3 value.

The fork subsystem 6 (combos, docs/proto/fork/combos.proto) is in the "combos" section.
The fork also adds behaviors = 4 to Notification; it is skipped as an unknown field.
"""

from dataclasses import dataclass
from enum import IntEnum

from .proto import Kind, pb


class ErrorCondition(IntEnum):
    GENERIC = 0
    UNLOCK_REQUIRED = 1
    RPC_NOT_FOUND = 2
    MSG_DECODE_FAILED = 3
    MSG_ENCODE_FAILED = 4


class LockState(IntEnum):
    LOCKED = 0
    UNLOCKED = 1


class SaveChangesErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    NOT_SUPPORTED = 2
    NO_SPACE = 3


class SetLayerBindingResult(IntEnum):
    OK = 0
    INVALID_LOCATION = 1
    INVALID_BEHAVIOR = 2
    INVALID_PARAMETERS = 3


class SetLayerPropsResult(IntEnum):
    OK = 0
    GENERIC = 1
    INVALID_ID = 2


class SetActivePhysicalLayoutErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    INVALID_LAYOUT_INDEX = 2


class MoveLayerErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    INVALID_LAYER = 2
    INVALID_DESTINATION = 3


class AddLayerErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    NO_SPACE = 2


class RemoveLayerErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    INVALID_INDEX = 2


class RestoreLayerErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    INVALID_ID = 2
    INVALID_INDEX = 3


# --- meta.proto -------------------------------------------------------------


@dataclass
class MetaResponse:
    no_response: bool | None = pb(1, Kind.BOOL, oneof="response_type")
    simple_error: ErrorCondition | None = pb(
        2, Kind.ENUM, enum_type=ErrorCondition, oneof="response_type"
    )


# --- core.proto -------------------------------------------------------------


@dataclass
class CoreRequest:
    get_device_info: bool | None = pb(1, Kind.BOOL, oneof="request_type")
    get_lock_state: bool | None = pb(2, Kind.BOOL, oneof="request_type")
    lock: bool | None = pb(3, Kind.BOOL, oneof="request_type")
    reset_settings: bool | None = pb(4, Kind.BOOL, oneof="request_type")


@dataclass
class GetDeviceInfoResponse:
    name: str = pb(1, Kind.STRING)
    serial_number: bytes = pb(2, Kind.BYTES)


@dataclass
class CoreResponse:
    get_device_info: GetDeviceInfoResponse | None = pb(
        1, Kind.MESSAGE, message=GetDeviceInfoResponse, oneof="response_type"
    )
    get_lock_state: LockState | None = pb(
        2, Kind.ENUM, enum_type=LockState, oneof="response_type"
    )
    reset_settings: bool | None = pb(4, Kind.BOOL, oneof="response_type")


@dataclass
class CoreNotification:
    lock_state_changed: LockState | None = pb(
        1, Kind.ENUM, enum_type=LockState, oneof="notification_type"
    )


# --- behaviors.proto --------------------------------------------------------


@dataclass
class GetBehaviorDetailsRequest:
    behavior_id: int = pb(1, Kind.UINT32)


@dataclass
class BehaviorsRequest:
    list_all_behaviors: bool | None = pb(1, Kind.BOOL, oneof="request_type")
    get_behavior_details: GetBehaviorDetailsRequest | None = pb(
        2, Kind.MESSAGE, message=GetBehaviorDetailsRequest, oneof="request_type"
    )


@dataclass
class ListAllBehaviorsResponse:
    behaviors: list[int] = pb(1, Kind.UINT32, repeated=True)


@dataclass
class BehaviorParameterValueDescriptionRange:
    min: int = pb(1, Kind.INT32)
    max: int = pb(2, Kind.INT32)


@dataclass
class BehaviorParameterNil:
    """Empty message: the parameter takes no value."""


@dataclass
class BehaviorParameterLayerId:
    """Empty message: the parameter is a layer id."""


@dataclass
class BehaviorParameterHidUsage:
    keyboard_max: int = pb(1, Kind.UINT32)
    consumer_max: int = pb(2, Kind.UINT32)


@dataclass
class BehaviorParameterValueDescription:
    name: str = pb(1, Kind.STRING)
    nil: BehaviorParameterNil | None = pb(
        2, Kind.MESSAGE, message=BehaviorParameterNil, oneof="value_type"
    )
    constant: int | None = pb(3, Kind.UINT32, oneof="value_type")
    range: BehaviorParameterValueDescriptionRange | None = pb(
        4, Kind.MESSAGE, message=BehaviorParameterValueDescriptionRange, oneof="value_type"
    )
    hid_usage: BehaviorParameterHidUsage | None = pb(
        5, Kind.MESSAGE, message=BehaviorParameterHidUsage, oneof="value_type"
    )
    layer_id: BehaviorParameterLayerId | None = pb(
        6, Kind.MESSAGE, message=BehaviorParameterLayerId, oneof="value_type"
    )


@dataclass
class BehaviorBindingParametersSet:
    param1: list[BehaviorParameterValueDescription] = pb(
        1, Kind.MESSAGE, message=BehaviorParameterValueDescription, repeated=True
    )
    param2: list[BehaviorParameterValueDescription] = pb(
        2, Kind.MESSAGE, message=BehaviorParameterValueDescription, repeated=True
    )


@dataclass
class GetBehaviorDetailsResponse:
    id: int = pb(1, Kind.UINT32)
    display_name: str = pb(2, Kind.STRING)
    metadata: list[BehaviorBindingParametersSet] = pb(
        3, Kind.MESSAGE, message=BehaviorBindingParametersSet, repeated=True
    )


@dataclass
class BehaviorsResponse:
    list_all_behaviors: ListAllBehaviorsResponse | None = pb(
        1, Kind.MESSAGE, message=ListAllBehaviorsResponse, oneof="response_type"
    )
    get_behavior_details: GetBehaviorDetailsResponse | None = pb(
        2, Kind.MESSAGE, message=GetBehaviorDetailsResponse, oneof="response_type"
    )


# --- keymap.proto -----------------------------------------------------------


@dataclass
class BehaviorBinding:
    behavior_id: int = pb(1, Kind.SINT32)
    param1: int = pb(2, Kind.UINT32)
    param2: int = pb(3, Kind.UINT32)


@dataclass
class Layer:
    id: int = pb(1, Kind.UINT32)
    name: str = pb(2, Kind.STRING)
    bindings: list[BehaviorBinding] = pb(3, Kind.MESSAGE, message=BehaviorBinding, repeated=True)


@dataclass
class Keymap:
    layers: list[Layer] = pb(1, Kind.MESSAGE, message=Layer, repeated=True)
    available_layers: int = pb(2, Kind.UINT32)
    max_layer_name_length: int = pb(3, Kind.UINT32)


@dataclass
class KeyPhysicalAttrs:
    width: int = pb(1, Kind.SINT32)
    height: int = pb(2, Kind.SINT32)
    x: int = pb(3, Kind.SINT32)
    y: int = pb(4, Kind.SINT32)
    r: int = pb(5, Kind.SINT32)
    rx: int = pb(6, Kind.SINT32)
    ry: int = pb(7, Kind.SINT32)


@dataclass
class PhysicalLayout:
    name: str = pb(1, Kind.STRING)
    keys: list[KeyPhysicalAttrs] = pb(2, Kind.MESSAGE, message=KeyPhysicalAttrs, repeated=True)


@dataclass
class PhysicalLayouts:
    active_layout_index: int = pb(1, Kind.UINT32)
    layouts: list[PhysicalLayout] = pb(2, Kind.MESSAGE, message=PhysicalLayout, repeated=True)


@dataclass
class SetLayerBindingRequest:
    layer_id: int = pb(1, Kind.UINT32)
    key_position: int = pb(2, Kind.INT32)
    binding: BehaviorBinding | None = pb(3, Kind.MESSAGE, message=BehaviorBinding)


@dataclass
class MoveLayerRequest:
    start_index: int = pb(1, Kind.UINT32)
    dest_index: int = pb(2, Kind.UINT32)


@dataclass
class AddLayerRequest:
    """Empty message."""


@dataclass
class RemoveLayerRequest:
    layer_index: int = pb(1, Kind.UINT32)


@dataclass
class RestoreLayerRequest:
    layer_id: int = pb(1, Kind.UINT32)
    at_index: int = pb(2, Kind.UINT32)


@dataclass
class SetLayerPropsRequest:
    layer_id: int = pb(1, Kind.UINT32)
    name: str = pb(2, Kind.STRING)


@dataclass
class KeymapRequest:
    get_keymap: bool | None = pb(1, Kind.BOOL, oneof="request_type")
    set_layer_binding: SetLayerBindingRequest | None = pb(
        2, Kind.MESSAGE, message=SetLayerBindingRequest, oneof="request_type"
    )
    check_unsaved_changes: bool | None = pb(3, Kind.BOOL, oneof="request_type")
    save_changes: bool | None = pb(4, Kind.BOOL, oneof="request_type")
    discard_changes: bool | None = pb(5, Kind.BOOL, oneof="request_type")
    get_physical_layouts: bool | None = pb(6, Kind.BOOL, oneof="request_type")
    set_active_physical_layout: int | None = pb(7, Kind.UINT32, oneof="request_type")
    move_layer: MoveLayerRequest | None = pb(
        8, Kind.MESSAGE, message=MoveLayerRequest, oneof="request_type"
    )
    add_layer: AddLayerRequest | None = pb(
        9, Kind.MESSAGE, message=AddLayerRequest, oneof="request_type"
    )
    remove_layer: RemoveLayerRequest | None = pb(
        10, Kind.MESSAGE, message=RemoveLayerRequest, oneof="request_type"
    )
    restore_layer: RestoreLayerRequest | None = pb(
        11, Kind.MESSAGE, message=RestoreLayerRequest, oneof="request_type"
    )
    set_layer_props: SetLayerPropsRequest | None = pb(
        12, Kind.MESSAGE, message=SetLayerPropsRequest, oneof="request_type"
    )


@dataclass
class AddLayerResponseDetails:
    index: int = pb(1, Kind.UINT32)
    layer: Layer | None = pb(2, Kind.MESSAGE, message=Layer)


@dataclass
class SaveChangesResponse:
    ok: bool | None = pb(1, Kind.BOOL, oneof="result")
    err: SaveChangesErrorCode | None = pb(
        2, Kind.ENUM, enum_type=SaveChangesErrorCode, oneof="result"
    )


@dataclass
class SetActivePhysicalLayoutResponse:
    ok: Keymap | None = pb(1, Kind.MESSAGE, message=Keymap, oneof="result")
    err: SetActivePhysicalLayoutErrorCode | None = pb(
        2, Kind.ENUM, enum_type=SetActivePhysicalLayoutErrorCode, oneof="result"
    )


@dataclass
class MoveLayerResponse:
    ok: Keymap | None = pb(1, Kind.MESSAGE, message=Keymap, oneof="result")
    err: MoveLayerErrorCode | None = pb(2, Kind.ENUM, enum_type=MoveLayerErrorCode, oneof="result")


@dataclass
class AddLayerResponse:
    ok: AddLayerResponseDetails | None = pb(
        1, Kind.MESSAGE, message=AddLayerResponseDetails, oneof="result"
    )
    err: AddLayerErrorCode | None = pb(2, Kind.ENUM, enum_type=AddLayerErrorCode, oneof="result")


@dataclass
class RemoveLayerOk:
    """Empty message: the layer was removed."""


@dataclass
class RemoveLayerResponse:
    ok: RemoveLayerOk | None = pb(1, Kind.MESSAGE, message=RemoveLayerOk, oneof="result")
    err: RemoveLayerErrorCode | None = pb(
        2, Kind.ENUM, enum_type=RemoveLayerErrorCode, oneof="result"
    )


@dataclass
class RestoreLayerResponse:
    ok: Layer | None = pb(1, Kind.MESSAGE, message=Layer, oneof="result")
    err: RestoreLayerErrorCode | None = pb(
        2, Kind.ENUM, enum_type=RestoreLayerErrorCode, oneof="result"
    )


@dataclass
class KeymapResponse:
    get_keymap: Keymap | None = pb(1, Kind.MESSAGE, message=Keymap, oneof="response_type")
    set_layer_binding: SetLayerBindingResult | None = pb(
        2, Kind.ENUM, enum_type=SetLayerBindingResult, oneof="response_type"
    )
    check_unsaved_changes: bool | None = pb(3, Kind.BOOL, oneof="response_type")
    save_changes: SaveChangesResponse | None = pb(
        4, Kind.MESSAGE, message=SaveChangesResponse, oneof="response_type"
    )
    discard_changes: bool | None = pb(5, Kind.BOOL, oneof="response_type")
    get_physical_layouts: PhysicalLayouts | None = pb(
        6, Kind.MESSAGE, message=PhysicalLayouts, oneof="response_type"
    )
    set_active_physical_layout: SetActivePhysicalLayoutResponse | None = pb(
        7, Kind.MESSAGE, message=SetActivePhysicalLayoutResponse, oneof="response_type"
    )
    move_layer: MoveLayerResponse | None = pb(
        8, Kind.MESSAGE, message=MoveLayerResponse, oneof="response_type"
    )
    add_layer: AddLayerResponse | None = pb(
        9, Kind.MESSAGE, message=AddLayerResponse, oneof="response_type"
    )
    remove_layer: RemoveLayerResponse | None = pb(
        10, Kind.MESSAGE, message=RemoveLayerResponse, oneof="response_type"
    )
    restore_layer: RestoreLayerResponse | None = pb(
        11, Kind.MESSAGE, message=RestoreLayerResponse, oneof="response_type"
    )
    set_layer_props: SetLayerPropsResult | None = pb(
        12, Kind.ENUM, enum_type=SetLayerPropsResult, oneof="response_type"
    )


@dataclass
class KeymapNotification:
    unsaved_changes_status_changed: bool | None = pb(1, Kind.BOOL, oneof="notification_type")


# --- combos.proto (fork, subsystem 6) ---------------------------------------


class SetComboResult(IntEnum):
    """The enum that SetCombo answers with (the fork names it SetComboResponse)."""

    OK = 0
    INVALID_LOCATION = 1
    INVALID_BEHAVIOR = 2
    INVALID_PARAMETERS = 3


class AddComboErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    NO_SPACE = 2
    INVALID_PARAMETERS = 3


class RemoveComboErrorCode(IntEnum):
    OK = 0
    GENERIC = 1
    INVALID_INDEX = 2


@dataclass
class Combo:
    """key_positions are physical key positions. layers is a bit mask of layer IDs (0 = all layers).
    timeout_ms and require_prior_idle_ms are sint32; -1 means disabled or the default."""

    key_positions: list[int] = pb(1, Kind.INT32, repeated=True)
    layers: int = pb(2, Kind.UINT32)
    binding: BehaviorBinding | None = pb(3, Kind.MESSAGE, message=BehaviorBinding)
    timeout_ms: int = pb(4, Kind.SINT32)
    require_prior_idle_ms: int = pb(5, Kind.SINT32)
    slow_release: bool = pb(6, Kind.BOOL)


@dataclass
class ComboEntry:
    index: int = pb(1, Kind.UINT32)
    combo: Combo | None = pb(2, Kind.MESSAGE, message=Combo)


@dataclass
class Combos:
    combos: list[ComboEntry] = pb(1, Kind.MESSAGE, message=ComboEntry, repeated=True)
    max_combos: int = pb(2, Kind.UINT32)
    max_keys_per_combo: int = pb(3, Kind.UINT32)


@dataclass
class SetComboRequest:
    index: int = pb(1, Kind.UINT32)
    combo: Combo | None = pb(2, Kind.MESSAGE, message=Combo)


@dataclass
class AddComboRequest:
    combo: Combo | None = pb(1, Kind.MESSAGE, message=Combo)


@dataclass
class AddComboResponseDetails:
    index: int = pb(1, Kind.UINT32)
    combo: Combo | None = pb(2, Kind.MESSAGE, message=Combo)


@dataclass
class AddComboResponse:
    ok: AddComboResponseDetails | None = pb(
        1, Kind.MESSAGE, message=AddComboResponseDetails, oneof="result"
    )
    err: AddComboErrorCode | None = pb(2, Kind.ENUM, enum_type=AddComboErrorCode, oneof="result")


@dataclass
class RemoveComboRequest:
    index: int = pb(1, Kind.UINT32)


@dataclass
class RemoveComboOk:
    """Empty message: the combo was removed."""


@dataclass
class RemoveComboResponse:
    ok: RemoveComboOk | None = pb(1, Kind.MESSAGE, message=RemoveComboOk, oneof="result")
    err: RemoveComboErrorCode | None = pb(
        2, Kind.ENUM, enum_type=RemoveComboErrorCode, oneof="result"
    )


@dataclass
class CombosSaveChangesResponse:
    """Same wire shape as the keymap SaveChangesResponse; the fork declares its own message."""

    ok: bool | None = pb(1, Kind.BOOL, oneof="result")
    err: SaveChangesErrorCode | None = pb(
        2, Kind.ENUM, enum_type=SaveChangesErrorCode, oneof="result"
    )


@dataclass
class CombosRequest:
    get_combos: bool | None = pb(1, Kind.BOOL, oneof="request_type")
    set_combo: SetComboRequest | None = pb(
        2, Kind.MESSAGE, message=SetComboRequest, oneof="request_type"
    )
    check_unsaved_changes: bool | None = pb(3, Kind.BOOL, oneof="request_type")
    save_changes: bool | None = pb(4, Kind.BOOL, oneof="request_type")
    discard_changes: bool | None = pb(5, Kind.BOOL, oneof="request_type")
    add_combo: AddComboRequest | None = pb(
        6, Kind.MESSAGE, message=AddComboRequest, oneof="request_type"
    )
    remove_combo: RemoveComboRequest | None = pb(
        7, Kind.MESSAGE, message=RemoveComboRequest, oneof="request_type"
    )


@dataclass
class CombosResponse:
    get_combos: Combos | None = pb(1, Kind.MESSAGE, message=Combos, oneof="response_type")
    set_combo: SetComboResult | None = pb(
        2, Kind.ENUM, enum_type=SetComboResult, oneof="response_type"
    )
    check_unsaved_changes: bool | None = pb(3, Kind.BOOL, oneof="response_type")
    save_changes: CombosSaveChangesResponse | None = pb(
        4, Kind.MESSAGE, message=CombosSaveChangesResponse, oneof="response_type"
    )
    discard_changes: bool | None = pb(5, Kind.BOOL, oneof="response_type")
    add_combo: AddComboResponse | None = pb(
        6, Kind.MESSAGE, message=AddComboResponse, oneof="response_type"
    )
    remove_combo: RemoveComboResponse | None = pb(
        7, Kind.MESSAGE, message=RemoveComboResponse, oneof="response_type"
    )


@dataclass
class CombosNotification:
    unsaved_changes_status_changed: bool | None = pb(
        1, Kind.BOOL, oneof="notification_type"
    )


# --- studio.proto (upstream, plus combos = 6) -------------------------------


@dataclass
class StudioRequest:
    request_id: int = pb(1, Kind.UINT32)
    core: CoreRequest | None = pb(3, Kind.MESSAGE, message=CoreRequest, oneof="subsystem")
    behaviors: BehaviorsRequest | None = pb(
        4, Kind.MESSAGE, message=BehaviorsRequest, oneof="subsystem"
    )
    keymap: KeymapRequest | None = pb(5, Kind.MESSAGE, message=KeymapRequest, oneof="subsystem")
    combos: CombosRequest | None = pb(6, Kind.MESSAGE, message=CombosRequest, oneof="subsystem")


@dataclass
class RequestResponse:
    request_id: int = pb(1, Kind.UINT32)
    meta: MetaResponse | None = pb(2, Kind.MESSAGE, message=MetaResponse, oneof="subsystem")
    core: CoreResponse | None = pb(3, Kind.MESSAGE, message=CoreResponse, oneof="subsystem")
    behaviors: BehaviorsResponse | None = pb(
        4, Kind.MESSAGE, message=BehaviorsResponse, oneof="subsystem"
    )
    keymap: KeymapResponse | None = pb(5, Kind.MESSAGE, message=KeymapResponse, oneof="subsystem")
    combos: CombosResponse | None = pb(6, Kind.MESSAGE, message=CombosResponse, oneof="subsystem")


@dataclass
class StudioNotification:
    core: CoreNotification | None = pb(
        2, Kind.MESSAGE, message=CoreNotification, oneof="subsystem"
    )
    keymap: KeymapNotification | None = pb(
        5, Kind.MESSAGE, message=KeymapNotification, oneof="subsystem"
    )
    combos: CombosNotification | None = pb(
        6, Kind.MESSAGE, message=CombosNotification, oneof="subsystem"
    )


@dataclass
class StudioResponse:
    request_response: RequestResponse | None = pb(
        1, Kind.MESSAGE, message=RequestResponse, oneof="type"
    )
    notification: StudioNotification | None = pb(
        2, Kind.MESSAGE, message=StudioNotification, oneof="type"
    )
