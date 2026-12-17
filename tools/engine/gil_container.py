from __future__ import annotations
import struct
from dataclasses import dataclass, field
from pathlib import Path
VERSION = 1
MAGIC = 806
TRAILER = 1657
SUBTYPE_LEVEL = 2
LEVEL_FIELD_ID = 1
LEVEL_FIELD_NAME = 2
LEVEL_FIELD_CREATOR_UID = 39
LEVEL_FIELD_TIMESTAMP = 40


class ContainerError(ValueError):
    pass


@dataclass(frozen=True)
class Container:
    subtype: int
    payload: bytes
    version: int = VERSION
    magic: int = MAGIC
    trailer: int = TRAILER


def decode_container(blob: bytes) -> Container:
    if len(blob) < 20:
        raise ContainerError(f'shorter than the 20-byte minimum: {len(blob)}')
    total = struct.unpack_from('>I', blob, 0)[0]
    if total != len(blob) - 4:
        raise ContainerError(f'declared length {total} != {len(blob) - 4} actual')
    version, magic, subtype, inner_len = struct.unpack_from('>IIII', blob, 4)
    if version != VERSION:
        raise ContainerError(f'unexpected version {version}')
    if magic != MAGIC:
        raise ContainerError(f'unexpected magic 0x{magic:x}, expected 0x{MAGIC:x}')
    if 20 + inner_len != total:
        raise ContainerError(f'inner length {inner_len} inconsistent with total {total}')
    payload = blob[20:20 + inner_len]
    trailer = struct.unpack_from('>I', blob, 20 + inner_len)[0]
    if trailer != TRAILER:
        raise ContainerError(f'unexpected trailer 0x{trailer:x}, expected 0x{TRAILER:x}')
    return Container(subtype=subtype, payload=payload, version=version, magic=magic, trailer=trailer)


def encode_container(container: Container) -> bytes:
    inner = container.payload
    total = 20 + len(inner)
    return struct.pack('>IIIII', total, container.version, container.magic, container.subtype, len(inner)) + inner + struct.pack('>I', container.trailer)
WIRE_VARINT = 0
WIRE_64BIT = 1
WIRE_LENGTH = 2
WIRE_32BIT = 5


@dataclass
class Field:
    number: int
    wire_type: int
    value: int | None = None
    data: bytes | None = None

    def children(self) -> list['Field']:
        if self.wire_type != WIRE_LENGTH or self.data is None:
            raise ContainerError(f'field {self.number} is not length-delimited')
        return parse_fields(self.data)

    def text(self) -> str:
        if self.wire_type != WIRE_LENGTH or self.data is None:
            raise ContainerError(f'field {self.number} is not length-delimited')
        return self.data.decode('utf-8')


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(buf):
            raise ContainerError('varint runs off the end of the buffer')
        byte = buf[pos]
        pos += 1
        result |= (byte & 127) << shift
        if not byte & 128:
            return (result, pos)
        shift += 7
        if shift > 63:
            raise ContainerError('varint longer than 10 bytes')


def write_varint(value: int) -> bytes:
    if value < 0:
        raise ContainerError(f'varint must be non-negative, got {value}')
    out = bytearray()
    while True:
        byte = value & 127
        value >>= 7
        if value:
            out.append(byte | 128)
        else:
            out.append(byte)
            return bytes(out)


def parse_fields(buf: bytes) -> list[Field]:
    fields: list[Field] = []
    pos = 0
    while pos < len(buf):
        key, pos = _read_varint(buf, pos)
        number, wire_type = (key >> 3, key & 7)
        if number == 0:
            raise ContainerError(f'field number 0 at offset {pos}')
        if wire_type == WIRE_VARINT:
            value, pos = _read_varint(buf, pos)
            fields.append(Field(number, wire_type, value=value))
        elif wire_type == WIRE_LENGTH:
            length, pos = _read_varint(buf, pos)
            if pos + length > len(buf):
                raise ContainerError(f'field {number} claims {length} bytes, only {len(buf) - pos} left')
            fields.append(Field(number, wire_type, data=buf[pos:pos + length]))
            pos += length
        elif wire_type == WIRE_64BIT:
            if pos + 8 > len(buf):
                raise ContainerError(f'field {number} truncated 64-bit value')
            fields.append(Field(number, wire_type, value=int.from_bytes(buf[pos:pos + 8], 'little')))
            pos += 8
        elif wire_type == WIRE_32BIT:
            if pos + 4 > len(buf):
                raise ContainerError(f'field {number} truncated 32-bit value')
            fields.append(Field(number, wire_type, value=int.from_bytes(buf[pos:pos + 4], 'little')))
            pos += 4
        else:
            raise ContainerError(f'field {number} has reserved wire type {wire_type}')
    return fields


def encode_fields(fields: list[Field]) -> bytes:
    out = bytearray()
    for f in fields:
        out += write_varint(f.number << 3 | f.wire_type)
        if f.wire_type == WIRE_VARINT:
            out += write_varint(f.value or 0)
        elif f.wire_type == WIRE_LENGTH:
            data = f.data or b''
            out += write_varint(len(data))
            out += data
        elif f.wire_type == WIRE_64BIT:
            out += (f.value or 0).to_bytes(8, 'little')
        elif f.wire_type == WIRE_32BIT:
            out += (f.value or 0).to_bytes(4, 'little')
        else:
            raise ContainerError(f'cannot encode wire type {f.wire_type}')
    return bytes(out)


def _first(fields: list[Field], number: int) -> Field | None:
    for f in fields:
        if f.number == number:
            return f
    return None


def _all(fields: list[Field], number: int) -> list[Field]:
    return [f for f in fields if f.number == number]


@dataclass
class Level:
    level_id: int
    name: str
    creator_uid: int | None = None
    timestamp: int | None = None
    raw: list[Field] = field(default_factory=list)

    @property
    def filename(self) -> str:
        return f'{self.level_id}.gil'


def parse_level(payload: bytes, level_id: int | None=None, *, allow_mismatch: bool=False) -> Level:
    fields = parse_fields(payload)
    name_field = _first(fields, LEVEL_FIELD_NAME)
    if name_field is None:
        raise ContainerError('level payload lacks field 2 (name)')
    id_field = _first(fields, LEVEL_FIELD_ID)
    if id_field is not None:
        declared = id_field.value or 0
        if level_id is not None and declared != level_id and (not allow_mismatch):
            raise ContainerError(f'field 1 says level {declared} but the file is named {level_id}')
        level_id = declared
    if level_id is None:
        raise ContainerError('level payload has no field 1; the file name must supply the id')
    uid_field = _first(fields, LEVEL_FIELD_CREATOR_UID)
    ts_field = _first(fields, LEVEL_FIELD_TIMESTAMP)
    return Level(level_id=level_id, name=name_field.text(), creator_uid=uid_field.value if uid_field else None, timestamp=ts_field.value if ts_field else None, raw=fields)


def build_level(level: Level) -> bytes:
    fields = []
    for f in level.raw:
        if f.number == LEVEL_FIELD_NAME:
            fields.append(Field(LEVEL_FIELD_NAME, WIRE_LENGTH, data=level.name.encode('utf-8')))
        elif f.number == LEVEL_FIELD_ID:
            fields.append(Field(LEVEL_FIELD_ID, WIRE_VARINT, value=level.level_id))
        else:
            fields.append(f)
    return encode_fields(fields)


def read_level(path: Path) -> Level:
    try:
        named_id = int(path.stem)
    except ValueError:
        named_id = None
    return parse_level(decode_container(path.read_bytes()).payload, level_id=named_id, allow_mismatch=True)
