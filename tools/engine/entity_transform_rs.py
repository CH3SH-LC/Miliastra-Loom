from __future__ import annotations
import struct
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
ROTATION_FIELD = eg.TRANSFORM_VECTOR_FIELDS[1]
SCALE_FIELD = eg.TRANSFORM_VECTOR_FIELDS[2]


class TransformRSError(ee.EntityEditError):
    pass


def encode_vector(triple: tuple[float, float, float]) -> bytes:
    fields: list[gc.Field] = []
    for number, value in ((1, triple[0]), (2, triple[1]), (3, triple[2])):
        if value != 0.0:
            raw = struct.pack('<f', value)
            fields.append(gc.Field(number, gc.WIRE_32BIT, value=int.from_bytes(raw, 'little')))
    return gc.encode_fields(fields)


def set_vector(tf_data: bytes, number: int, triple: tuple[float, float, float]) -> bytes:
    fields = gc.parse_fields(tf_data)
    encoded = encode_vector(triple)
    out: list[gc.Field] = []
    replaced = False
    for child in fields:
        if child.number == number:
            if child.wire_type != gc.WIRE_LENGTH:
                raise TransformRSError(f'transform field {number} is wire type {child.wire_type}, not a vector message')
            replaced = True
            out.append(gc.Field(number, gc.WIRE_LENGTH, data=encoded))
            continue
        out.append(child)
    if not replaced and encoded:
        at = next((i for i, child in enumerate(out) if child.number > number), len(out))
        out.insert(at, gc.Field(number, gc.WIRE_LENGTH, data=encoded))
    return gc.encode_fields(out)


def _rewrite_wrapper(kids: list[gc.Field], number: int, triple: tuple[float, float, float]) -> bytes:
    found = False
    out: list[gc.Field] = []
    for child in kids:
        if child.number == eg.TRANSFORM_PAYLOAD_FIELD and child.wire_type == gc.WIRE_LENGTH:
            if found:
                raise TransformRSError('transform wrapper carries several field 11 payloads')
            out.append(gc.Field(child.number, gc.WIRE_LENGTH, data=set_vector(child.data or b'', number, triple)))
            found = True
        else:
            out.append(child)
    if not found:
        raise TransformRSError(f'transform wrapper has no field {eg.TRANSFORM_PAYLOAD_FIELD} payload')
    return gc.encode_fields(out)


def rewrite_record(body: bytes, number: int, triple: tuple[float, float, float]) -> bytes:
    fields = gc.parse_fields(body)
    found = 0
    out: list[gc.Field] = []
    for child in fields:
        if child.number == eg.TRANSFORM_GROUP and child.wire_type == gc.WIRE_LENGTH:
            kids = gc.parse_fields(child.data or b'')
            if ee._is_transform_wrapper(kids):
                found += 1
                out.append(gc.Field(child.number, gc.WIRE_LENGTH, data=_rewrite_wrapper(kids, number, triple)))
                continue
        out.append(child)
    if found == 0:
        raise TransformRSError(f'record has no group {eg.TRANSFORM_GROUP} / kind {eg.TRANSFORM_KIND} transform')
    if found > 1:
        raise TransformRSError(f'record carries {found} transform wrappers; shape disagreement')
    return gc.encode_fields(out)
