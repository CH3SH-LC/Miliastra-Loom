from __future__ import annotations
import struct
import entity_geometry as eg
import gil_container as gc
ENTITY_ENTRY_FIELD = 1
POSITION_FIELD = eg.TRANSFORM_VECTOR_FIELDS[0]


class EntityEditError(ValueError):
    pass


def _table_field(top: list[gc.Field]) -> int:
    indices = [i for i, f in enumerate(top) if f.number == eg.ENTITY_TABLE_FIELD and f.wire_type == gc.WIRE_LENGTH]
    if len(indices) != 1:
        raise EntityEditError(f'root field {eg.ENTITY_TABLE_FIELD} occurs {len(indices)} times; need exactly 1')
    return indices[0]


def _entry_id(entry: gc.Field) -> int | None:
    if entry.wire_type != gc.WIRE_LENGTH or entry.data is None:
        return None
    for child in gc.parse_fields(entry.data):
        if child.number == eg.ENTRY_ID_FIELD and child.wire_type == gc.WIRE_VARINT:
            return child.value
    return None


def _rebuild(container: gc.Container, payload: bytes) -> bytes:
    return gc.encode_container(gc.Container(subtype=container.subtype, payload=payload, version=container.version, magic=container.magic, trailer=container.trailer))


def _level_payload(blob: bytes, source: str='<bytes>') -> gc.Container:
    container = gc.decode_container(blob)
    if container.subtype != gc.SUBTYPE_LEVEL:
        raise EntityEditError(f'{source} is container subtype {container.subtype}, not a level (2)')
    return container


def _is_transform_wrapper(kids: list[gc.Field]) -> bool:
    return bool(kids) and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT) and (kids[0].value == eg.TRANSFORM_KIND)


def encode_vec(x: float, y: float, z: float) -> bytes:
    fields: list[gc.Field] = []
    for number, value in ((1, x), (2, y), (3, z)):
        if value != 0.0:
            raw = struct.pack('<f', value)
            fields.append(gc.Field(number, gc.WIRE_32BIT, value=int.from_bytes(raw, 'little')))
    return gc.encode_fields(fields)


def _rewrite_transform(tf_data: bytes, position: tuple[float, float, float]) -> bytes:
    fields = gc.parse_fields(tf_data)
    replaced = False
    out: list[gc.Field] = []
    for child in fields:
        if child.number == POSITION_FIELD and child.wire_type == gc.WIRE_LENGTH and (not replaced):
            out.append(gc.Field(POSITION_FIELD, gc.WIRE_LENGTH, data=encode_vec(*position)))
            replaced = True
        else:
            out.append(child)
    if not replaced:
        out.insert(0, gc.Field(POSITION_FIELD, gc.WIRE_LENGTH, data=encode_vec(*position)))
    return gc.encode_fields(out)


def _rewrite_wrapper(kids: list[gc.Field], position: tuple[float, float, float]) -> bytes:
    found = False
    out: list[gc.Field] = []
    for child in kids:
        if child.number == eg.TRANSFORM_PAYLOAD_FIELD and child.wire_type == gc.WIRE_LENGTH:
            out.append(gc.Field(child.number, gc.WIRE_LENGTH, data=_rewrite_transform(child.data or b'', position)))
            found = True
        else:
            out.append(child)
    if not found:
        raise EntityEditError(f'transform wrapper has no field {eg.TRANSFORM_PAYLOAD_FIELD} payload')
    return gc.encode_fields(out)


def build_minimal_record(template: 'eg.EntityRecord', entity_id: int, position: tuple[float, float, float]) -> bytes:
    out: list[gc.Field] = []
    for child in template.fields:
        if child.number == eg.ENTRY_ID_FIELD:
            out.append(gc.Field(eg.ENTRY_ID_FIELD, gc.WIRE_VARINT, value=entity_id))
        elif child.number == eg.ENTRY_REF_FIELD:
            out.append(gc.Field(eg.ENTRY_REF_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=entity_id)])))
        elif child.number == eg.TRANSFORM_GROUP and child.wire_type == gc.WIRE_LENGTH:
            kids = gc.parse_fields(child.data or b'')
            if _is_transform_wrapper(kids):
                out.append(gc.Field(child.number, gc.WIRE_LENGTH, data=_rewrite_wrapper(kids, position)))
            else:
                out.append(child)
        else:
            out.append(child)
    body = gc.encode_fields(out)
    got = gc.parse_fields(body)
    if not any((f.number == eg.ENTRY_ID_FIELD for f in got)):
        raise EntityEditError('built record lost its id field')
    return body
