from __future__ import annotations
import struct
from dataclasses import dataclass, field as dc_field
import gil_container as gc
ENTITY_TABLE_FIELD = 5
ENTRY_ID_FIELD = 1
ENTRY_REF_FIELD = 2
ENTRY_TAG_FIELD = 8
COMPONENT_GROUPS = (5, 6, 7)
TRANSFORM_GROUP = 6
TRANSFORM_KIND = 1
TRANSFORM_PAYLOAD_FIELD = 11
TRANSFORM_VECTOR_FIELDS = (1, 2, 3)
WIRE_FLOAT32 = 5
CONTAINER_HEADER = 20


class EntityGeometryError(gc.ContainerError):
    pass


@dataclass(frozen=True)
class FieldRef:
    field: gc.Field
    key_offset: int
    value_offset: int

    @property
    def number(self) -> int:
        return self.field.number

    @property
    def wire_type(self) -> int:
        return self.field.wire_type

    @property
    def data(self) -> bytes | None:
        return self.field.data

    @property
    def value(self) -> int | None:
        return self.field.value


def walk_fields(buf: bytes, base: int=0) -> list[FieldRef]:
    out: list[FieldRef] = []
    pos = 0
    n = len(buf)
    while pos < n:
        start = pos
        key, pos = gc._read_varint(buf, pos)
        number, wire_type = (key >> 3, key & 7)
        if number == 0:
            raise gc.ContainerError(f'field number 0 at offset {base + pos}')
        if wire_type == gc.WIRE_VARINT:
            value_off = pos
            value, pos = gc._read_varint(buf, pos)
            out.append(FieldRef(gc.Field(number, wire_type, value=value), base + start, base + value_off))
        elif wire_type == gc.WIRE_LENGTH:
            length, pos = gc._read_varint(buf, pos)
            if pos + length > n:
                raise gc.ContainerError(f'field {number} claims {length} bytes, only {n - pos} left')
            value_off = pos
            data = buf[pos:pos + length]
            pos += length
            out.append(FieldRef(gc.Field(number, wire_type, data=data), base + start, base + value_off))
        elif wire_type == gc.WIRE_64BIT:
            if pos + 8 > n:
                raise gc.ContainerError(f'field {number} truncated 64-bit value')
            value_off = pos
            value = int.from_bytes(buf[pos:pos + 8], 'little')
            pos += 8
            out.append(FieldRef(gc.Field(number, wire_type, value=value), base + start, base + value_off))
        elif wire_type == gc.WIRE_32BIT:
            if pos + 4 > n:
                raise gc.ContainerError(f'field {number} truncated 32-bit value')
            value_off = pos
            value = int.from_bytes(buf[pos:pos + 4], 'little')
            pos += 4
            out.append(FieldRef(gc.Field(number, wire_type, value=value), base + start, base + value_off))
        else:
            raise gc.ContainerError(f'field {number} has reserved wire type {wire_type}')
    return out


@dataclass
class Vec:
    components: dict[int, float] = dc_field(default_factory=dict)

    def get(self, component: int, default: float=0.0) -> float:
        return self.components.get(component, default)

    def triple(self) -> tuple[float, float, float]:
        return (self.get(1), self.get(2), self.get(3))

    @property
    def is_zero(self) -> bool:
        return all((v == 0.0 for v in self.components.values()))

    def __str__(self) -> str:
        if not self.components:
            return '(0, 0, 0)'
        parts = ', '.join((f'{k}:{v:g}' for k, v in sorted(self.components.items())))
        return '{' + parts + '}'


@dataclass
class Transform:
    vector_fields: dict[int, Vec] = dc_field(default_factory=dict)
    scalar_fields: dict[int, int] = dc_field(default_factory=dict)

    def vector(self, number: int) -> Vec:
        return self.vector_fields.get(number, Vec())

    @property
    def position(self) -> Vec:
        return self.vector(TRANSFORM_VECTOR_FIELDS[0])

    @property
    def rotation(self) -> Vec:
        return self.vector(TRANSFORM_VECTOR_FIELDS[1])

    @property
    def scale(self) -> Vec:
        return self.vector(TRANSFORM_VECTOR_FIELDS[2])


@dataclass
class Component:
    group: int
    kind: int | None
    payload_field: int | None
    payload: gc.Field | None
    payload_offset: int = -1
    raw: list[gc.Field] = dc_field(default_factory=list)

    @property
    def payload_len(self) -> int:
        return len(self.payload.data) if self.payload and self.payload.data is not None else 0


@dataclass
class EntityRecord:
    index: int
    key_offset: int
    value_offset: int
    fields: list[gc.Field] = dc_field(default_factory=list)
    components: list[Component] = dc_field(default_factory=list)
    transform: Transform | None = None

    @property
    def entity_id(self) -> int | None:
        f = gc._first(self.fields, ENTRY_ID_FIELD)
        return f.value if f is not None else None

    @property
    def ref(self) -> dict[int, int]:
        f = gc._first(self.fields, ENTRY_REF_FIELD)
        if f is None or f.wire_type != gc.WIRE_LENGTH or f.data is None:
            return {}
        return {c.number: c.value for c in gc.parse_fields(f.data) if c.wire_type == gc.WIRE_VARINT}

    @property
    def tag(self) -> int | None:
        f = gc._first(self.fields, ENTRY_TAG_FIELD)
        return f.value if f is not None else None

    @property
    def raw_bytes(self) -> bytes:
        return gc.encode_fields(self.fields)

    def component(self, group: int, kind: int) -> Component | None:
        for c in self.components:
            if c.group == group and c.kind == kind:
                return c
        return None

    @property
    def signature(self) -> tuple[tuple[int, int | None], ...]:
        return tuple(sorted(((c.group, c.kind) for c in self.components)))


def _make_vec(field: gc.Field) -> Vec:
    out: dict[int, float] = {}
    if field.wire_type != gc.WIRE_LENGTH or field.data is None:
        return Vec(out)
    for child in gc.parse_fields(field.data):
        if child.wire_type == WIRE_FLOAT32 and child.value is not None:
            out[child.number] = struct.unpack('<f', child.value.to_bytes(4, 'little'))[0]
    return Vec(out)


def _make_component(group: int, ref: FieldRef) -> Component:
    kids = gc.parse_fields(ref.data or b'')
    kind = kids[0].value if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT) else None
    payload: gc.Field | None = None
    payload_field: int | None = None
    for child in kids:
        if child.number != 1:
            payload = child
            payload_field = child.number
            break
    payload_offset = -1
    if payload is not None:
        inner = walk_fields(ref.data or b'', ref.value_offset)
        for child in inner:
            if child.number == payload_field:
                payload_offset = child.value_offset
                break
    return Component(group=group, kind=kind, payload_field=payload_field, payload=payload, payload_offset=payload_offset, raw=kids)


def _make_transform(wrapper: Component) -> Transform | None:
    if wrapper.payload is None or wrapper.payload.wire_type != gc.WIRE_LENGTH:
        return None
    tf = Transform()
    for child in gc.parse_fields(wrapper.payload.data or b''):
        if child.wire_type == gc.WIRE_LENGTH and child.number in TRANSFORM_VECTOR_FIELDS:
            tf.vector_fields[child.number] = _make_vec(child)
        elif child.wire_type == gc.WIRE_VARINT and child.value is not None:
            tf.scalar_fields[child.number] = child.value
    return tf


def read_entity_records_blob(blob: bytes, source: str='<bytes>') -> list[EntityRecord]:
    container = gc.decode_container(blob)
    if container.subtype != gc.SUBTYPE_LEVEL:
        raise EntityGeometryError(f'{source} is container subtype {container.subtype}, not a level (2)')
    root = walk_fields(container.payload, CONTAINER_HEADER)
    table = next((r for r in root if r.number == ENTITY_TABLE_FIELD), None)
    if table is None or table.data is None:
        return []
    records: list[EntityRecord] = []
    for index, entry in enumerate(walk_fields(table.data, table.value_offset)):
        if entry.wire_type != gc.WIRE_LENGTH or entry.data is None:
            continue
        fields = gc.parse_fields(entry.data)
        record = EntityRecord(index=index, key_offset=entry.key_offset, value_offset=entry.value_offset, fields=fields)
        for child in walk_fields(entry.data, entry.value_offset):
            if child.number in COMPONENT_GROUPS:
                record.components.append(_make_component(child.number, child))
        wrapper = record.component(TRANSFORM_GROUP, TRANSFORM_KIND)
        if wrapper is not None:
            record.transform = _make_transform(wrapper)
        records.append(record)
    return records
