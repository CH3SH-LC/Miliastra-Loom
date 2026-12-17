from __future__ import annotations
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc


class CopyError(ee.EntityEditError):
    pass


def wrapper_kind(field: gc.Field) -> int | None:
    if field.wire_type != gc.WIRE_LENGTH or field.data is None:
        return None
    kids = gc.parse_fields(field.data)
    if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT):
        return kids[0].value
    return None


def wrapper_indices(fields: list[gc.Field], group: int, kind: int) -> list[int]:
    return [i for i, f in enumerate(fields) if f.number == group and wrapper_kind(f) == kind]


def group_indices(fields: list[gc.Field], group: int) -> list[int]:
    return [i for i, f in enumerate(fields) if f.number == group]


def wrapper_bytes(field: gc.Field) -> bytes:
    return gc.encode_fields([field])


def _find_unique(records: list[eg.EntityRecord], entity_id: int, where: str) -> eg.EntityRecord:
    matches = [r for r in records if r.entity_id == entity_id]
    if not matches:
        raise CopyError(f'entity {entity_id} not present in {where}')
    if len(matches) > 1:
        raise CopyError(f'entity {entity_id} appears {len(matches)} times in {where}; refusing to guess')
    return matches[0]


def _append_wrapper(blob: bytes, entity_id: int, group: int, kind: int, wrapper: gc.Field) -> tuple[bytes, dict]:
    container = ee._level_payload(blob)
    top = gc.parse_fields(container.payload)
    index = ee._table_field(top)
    entries = gc.parse_fields(top[index].data or b'')
    matches = [i for i, e in enumerate(entries) if ee._entry_id(e) == entity_id]
    if len(matches) != 1:
        raise CopyError(f'entity {entity_id} occurs {len(matches)} times in root field 5; need exactly 1')
    at = matches[0]
    body = entries[at].data or b''
    fields = gc.parse_fields(body)
    if wrapper_indices(fields, group, kind):
        raise CopyError(f'entity {entity_id} already carries a (group {group}, kind {kind}) wrapper')
    spots = group_indices(fields, group)
    if not spots:
        raise CopyError(f'entity {entity_id} has no field {group} at all; there is no group list end to append to (this primitive never invents an insertion position)')
    insert_at = spots[-1] + 1
    fields.insert(insert_at, wrapper)
    new_body = gc.encode_fields(fields)
    info = {'entityIndex': at, 'insertAt': insert_at, 'groupWrapperCountBefore': len(spots), 'groupWrapperCountAfter': len(spots) + 1, 'bodyBytesBefore': len(body), 'bodyBytesAfter': len(new_body), 'bodyGrowthBytes': len(new_body) - len(body)}
    entries[at] = gc.Field(ee.ENTITY_ENTRY_FIELD, gc.WIRE_LENGTH, data=new_body)
    top[index] = gc.Field(eg.ENTITY_TABLE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return (ee._rebuild(container, gc.encode_fields(top)), info)
