"""Protobuf wire codec for the ZMK Studio schema (proto3 subset, no dependencies).

A message is a dataclass. Each field is declared with pb(), which stores a
FieldSpec in the field metadata. encode() and decode() read those specs.

Supported: varint, zigzag sint32, int32 (a negative value takes 10 bytes), bool,
enum, string, bytes, nested messages, oneof members and repeated fields.
Repeated numeric fields are written packed and read packed or unpacked.
Unknown fields and fields with a wrong wire type are skipped.
"""

import dataclasses
import enum
import functools
from dataclasses import dataclass
from typing import Any, TypeVar

WIRE_VARINT = 0
WIRE_I64 = 1
WIRE_LEN = 2
WIRE_I32 = 5

_MASK32 = 0xFFFF_FFFF
_MASK64 = 0xFFFF_FFFF_FFFF_FFFF
_MAX_VARINT_BYTES = 10
_SPEC_KEY = "zmk_pb"

M = TypeVar("M")


class DecodeError(ValueError):
    """The bytes do not match the declared schema."""


class Kind(enum.Enum):
    UINT32 = "uint32"
    INT32 = "int32"
    SINT32 = "sint32"
    BOOL = "bool"
    ENUM = "enum"
    STRING = "string"
    BYTES = "bytes"
    MESSAGE = "message"


_VARINT_KINDS = frozenset({Kind.UINT32, Kind.INT32, Kind.SINT32, Kind.BOOL, Kind.ENUM})
_SCALAR_DEFAULTS: dict[Kind, Any] = {
    Kind.UINT32: 0,
    Kind.INT32: 0,
    Kind.SINT32: 0,
    Kind.ENUM: 0,
    Kind.BOOL: False,
    Kind.STRING: "",
    Kind.BYTES: b"",
}


@dataclass(frozen=True)
class FieldSpec:
    number: int
    kind: Kind
    message: type | None
    enum_type: type | None
    repeated: bool
    oneof: str | None


def pb(
    number: int,
    kind: Kind,
    *,
    message: type | None = None,
    enum_type: type | None = None,
    repeated: bool = False,
    oneof: str | None = None,
) -> Any:
    """Declare a protobuf field. Use the result as a dataclass field default.

    Oneof members and message fields default to None ("not set"). Repeated
    fields default to an empty list. Other scalars use their proto3 default.
    """
    if (kind is Kind.MESSAGE) != (message is not None):
        raise TypeError("message= is required for Kind.MESSAGE, and only for it")
    if enum_type is not None and kind is not Kind.ENUM:
        raise TypeError("enum_type= is only valid for Kind.ENUM")
    spec = FieldSpec(number, kind, message, enum_type, repeated, oneof)
    metadata = {_SPEC_KEY: spec}
    if repeated:
        return dataclasses.field(default_factory=list, metadata=metadata)
    if kind is Kind.MESSAGE or oneof is not None:
        return dataclasses.field(default=None, metadata=metadata)
    return dataclasses.field(default=_SCALAR_DEFAULTS[kind], metadata=metadata)


@dataclass(frozen=True)
class _Field:
    name: str
    spec: FieldSpec
    default: Any


@dataclass(frozen=True)
class _Plan:
    fields: tuple[_Field, ...]
    by_number: dict[int, _Field]


@functools.cache
def _plan(cls: type) -> _Plan:
    fields: list[_Field] = []
    for info in dataclasses.fields(cls):
        spec = info.metadata.get(_SPEC_KEY)
        if not isinstance(spec, FieldSpec):
            raise TypeError(f"{cls.__name__}.{info.name} has no pb() declaration")
        default = None if info.default is dataclasses.MISSING else info.default
        fields.append(_Field(info.name, spec, default))
    by_number: dict[int, _Field] = {}
    for item in fields:
        if item.spec.number in by_number:
            raise TypeError(f"{cls.__name__}: field number {item.spec.number} is used twice")
        by_number[item.spec.number] = item
    return _Plan(tuple(fields), by_number)


# --- encoding ---------------------------------------------------------------


def encode(message: object) -> bytes:
    out = bytearray()
    _write_message(out, message)
    return bytes(out)


def _write_message(out: bytearray, message: object) -> None:
    for item in _plan(type(message)).fields:
        value = getattr(message, item.name)
        spec = item.spec
        if spec.repeated:
            if value:
                _write_repeated(out, spec, value)
        elif spec.oneof is not None or spec.kind is Kind.MESSAGE:
            if value is not None:
                _write_value(out, spec, value)
        elif value != item.default:
            _write_value(out, spec, value)


def _write_repeated(out: bytearray, spec: FieldSpec, values: list[Any]) -> None:
    if spec.kind in _VARINT_KINDS:
        body = bytearray()
        for value in values:
            _put_varint(body, _varint_bits(spec, value))
        _put_len(out, spec.number, bytes(body))
    else:
        for value in values:
            _write_value(out, spec, value)


def _write_value(out: bytearray, spec: FieldSpec, value: Any) -> None:
    if spec.kind in _VARINT_KINDS:
        _put_tag(out, spec.number, WIRE_VARINT)
        _put_varint(out, _varint_bits(spec, value))
    elif spec.kind is Kind.STRING:
        _put_len(out, spec.number, str(value).encode("utf-8"))
    elif spec.kind is Kind.BYTES:
        _put_len(out, spec.number, bytes(value))
    else:
        _put_len(out, spec.number, encode(value))


def _varint_bits(spec: FieldSpec, value: Any) -> int:
    """The unsigned varint value for one scalar, following the field kind."""
    if spec.kind is Kind.BOOL:
        return 1 if value else 0
    number = int(value)
    if spec.kind is Kind.UINT32:
        if not 0 <= number <= _MASK32:
            raise ValueError(f"uint32 out of range: {number}")
        return number
    if spec.kind is Kind.SINT32:
        _check_int32(number)
        return ((number << 1) ^ (number >> 31)) & _MASK32
    _check_int32(number)  # INT32 and ENUM: two's complement, 10 bytes if negative
    return number & _MASK64


def _check_int32(number: int) -> None:
    if not -(1 << 31) <= number < (1 << 31):
        raise ValueError(f"int32 out of range: {number}")


def _put_varint(out: bytearray, value: int) -> None:
    while value > 0x7F:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)


def _put_tag(out: bytearray, number: int, wire: int) -> None:
    _put_varint(out, (number << 3) | wire)


def _put_len(out: bytearray, number: int, data: bytes) -> None:
    _put_tag(out, number, WIRE_LEN)
    _put_varint(out, len(data))
    out += data


# --- decoding ---------------------------------------------------------------


def decode(cls: type[M], data: bytes) -> M:
    plan = _plan(cls)
    values: dict[str, Any] = {}
    pos = 0
    end = len(data)
    while pos < end:
        tag, pos = _read_varint(data, pos, end)
        number, wire = tag >> 3, tag & 0x7
        if number == 0:
            raise DecodeError("field number 0 is not allowed")
        item = plan.by_number.get(number)
        if item is None or not _wire_matches(item.spec, wire):
            pos = _skip(data, pos, end, wire)
        else:
            pos = _read_field(values, item, data, pos, end, wire)
    return cls(**{item.name: values[item.name] for item in plan.fields if item.name in values})


def _wire_matches(spec: FieldSpec, wire: int) -> bool:
    if spec.kind in _VARINT_KINDS:
        return wire == WIRE_VARINT or (wire == WIRE_LEN and spec.repeated)
    return wire == WIRE_LEN


def _read_field(
    values: dict[str, Any], item: _Field, data: bytes, pos: int, end: int, wire: int
) -> int:
    spec = item.spec
    if wire == WIRE_LEN and spec.kind in _VARINT_KINDS:  # packed repeated scalars
        length, pos = _read_varint(data, pos, end)
        stop = _bounded(pos, length, end)
        items = values.setdefault(item.name, [])
        while pos < stop:
            raw, pos = _read_varint(data, pos, stop)
            items.append(_from_varint(spec, raw))
        return stop
    if wire == WIRE_VARINT:
        raw, pos = _read_varint(data, pos, end)
        value = _from_varint(spec, raw)
    else:
        length, pos = _read_varint(data, pos, end)
        stop = _bounded(pos, length, end)
        value = _from_len(spec, data[pos:stop])
        pos = stop
    if spec.repeated:
        values.setdefault(item.name, []).append(value)
    else:
        values[item.name] = value
    return pos


def _from_varint(spec: FieldSpec, raw: int) -> Any:
    if spec.kind is Kind.BOOL:
        return raw != 0
    low = raw & _MASK32
    if spec.kind is Kind.UINT32:
        return low
    if spec.kind is Kind.SINT32:
        return (low >> 1) ^ -(low & 1)
    value = low - (1 << 32) if low >= (1 << 31) else low  # INT32 and ENUM
    if spec.kind is Kind.ENUM and spec.enum_type is not None:
        try:
            return spec.enum_type(value)
        except ValueError:
            return value  # a value this schema does not name: keep the number
    return value


def _from_len(spec: FieldSpec, chunk: bytes) -> Any:
    if spec.kind is Kind.STRING:
        try:
            return chunk.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DecodeError(f"invalid UTF-8 in string field {spec.number}") from exc
    if spec.kind is Kind.BYTES:
        return bytes(chunk)
    if spec.message is None:
        raise TypeError(f"field {spec.number} has no message type")
    return decode(spec.message, chunk)


def _read_varint(data: bytes, pos: int, end: int) -> tuple[int, int]:
    result = 0
    shift = 0
    for _ in range(_MAX_VARINT_BYTES):
        if pos >= end:
            raise DecodeError("truncated varint")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, pos
        shift += 7
    raise DecodeError("varint longer than 10 bytes")


def _bounded(pos: int, length: int, end: int) -> int:
    stop = pos + length
    if stop > end:
        raise DecodeError("length runs past the end of the message")
    return stop


def _skip(data: bytes, pos: int, end: int, wire: int) -> int:
    if wire == WIRE_VARINT:
        _, pos = _read_varint(data, pos, end)
        return pos
    if wire == WIRE_I64:
        return _bounded(pos, 8, end)
    if wire == WIRE_LEN:
        length, pos = _read_varint(data, pos, end)
        return _bounded(pos, length, end)
    if wire == WIRE_I32:
        return _bounded(pos, 4, end)
    raise DecodeError(f"unsupported wire type {wire} (groups are not used by the schema)")
