from __future__ import annotations
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
TAG_GROUP = 5
TAG_KIND = 30
TAG_PAYLOAD_FIELD = 40
TAG_REF_FIELD = 1
REF_INDEX_FIELD = 1
REF_CONST_FIELD = 2
REF_CONST_VALUE = 1


class UnitTagError(ee.EntityEditError):
    pass


def _wrapper_kind(wrapper: gc.Field) -> int | None:
    if wrapper.wire_type != gc.WIRE_LENGTH or wrapper.data is None:
        return None
    kids = gc.parse_fields(wrapper.data)
    if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT):
        return kids[0].value
    return None


def _tag_indices(entry_fields: list[gc.Field]) -> list[int]:
    return [i for i, f in enumerate(entry_fields) if f.number == TAG_GROUP and _wrapper_kind(f) == TAG_KIND]


def _ref_index(raw: bytes) -> dict:
    fields = gc.parse_fields(raw)
    index = None
    for f in fields:
        if f.number == REF_INDEX_FIELD and f.wire_type == gc.WIRE_VARINT:
            if index is not None:
                raise UnitTagError('tag reference carries field 1 more than once')
            index = f.value
        elif f.number == REF_CONST_FIELD and f.wire_type == gc.WIRE_VARINT:
            if f.value != REF_CONST_VALUE:
                raise UnitTagError(f'tag reference field {REF_CONST_FIELD} is {f.value}, not the sample constant {REF_CONST_VALUE}')
        else:
            raise UnitTagError(f'tag reference carries unexpected field {f.number} (wire {f.wire_type}); refusing to edit a shape the samples never showed')
    if index is None:
        raise UnitTagError('tag reference has no field-1 varint index')
    return {'index': index, 'hex': raw.hex()}


def _payload_refs(payload: bytes) -> list[dict]:
    refs = []
    for f in gc.parse_fields(payload):
        if f.number != TAG_REF_FIELD or f.wire_type != gc.WIRE_LENGTH or f.data is None:
            raise UnitTagError(f'tag payload carries field {f.number} (wire {f.wire_type}), expected only field {TAG_REF_FIELD} messages')
        refs.append(_ref_index(f.data))
    return refs


def _state(body: bytes) -> dict:
    fields = gc.parse_fields(body)
    indices = _tag_indices(fields)
    if not indices:
        return {'present': False, 'indices': [], 'refs': [], 'payloadHex': None}
    if len(indices) > 1:
        raise UnitTagError(f'record carries {len(indices)} kind-30 wrappers')
    wrapper_kids = gc.parse_fields(fields[indices[0]].data or b'')
    payload = next((k.data or b'' for k in wrapper_kids if k.number == TAG_PAYLOAD_FIELD and k.wire_type == gc.WIRE_LENGTH), None)
    if payload is None:
        raise UnitTagError(f'kind-30 wrapper has no field {TAG_PAYLOAD_FIELD} payload')
    refs = _payload_refs(payload)
    return {'present': True, 'indices': [r['index'] for r in refs], 'refs': refs, 'payloadHex': payload.hex()}


def _payload_bytes(refs: list[dict]) -> bytes:
    return gc.encode_fields([gc.Field(TAG_REF_FIELD, gc.WIRE_LENGTH, data=bytes.fromhex(r['hex']) if r['hex'] else b'') for r in refs])


def _new_ref(tag_index: int) -> gc.Field:
    return gc.Field(TAG_REF_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(REF_INDEX_FIELD, gc.WIRE_VARINT, value=tag_index), gc.Field(REF_CONST_FIELD, gc.WIRE_VARINT, value=REF_CONST_VALUE)]))


def _new_wrapper(tag_index: int) -> gc.Field:
    payload = gc.encode_fields([_new_ref(tag_index)])
    wrapper = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=TAG_KIND), gc.Field(TAG_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=payload)])
    return gc.Field(TAG_GROUP, gc.WIRE_LENGTH, data=wrapper)


def _insert_wrapper(fields: list[gc.Field], wrapper: gc.Field) -> list[gc.Field]:
    at = max((i for i, f in enumerate(fields) if f.number == TAG_GROUP), default=-1)
    return fields[:at + 1] + [wrapper] + fields[at + 1:]


def _rewrite_payload(entry_fields: list[gc.Field], at: int, refs: list[dict], drop_wrapper: bool) -> list[gc.Field]:
    if drop_wrapper:
        return entry_fields[:at] + entry_fields[at + 1:]
    wrapper_kids = gc.parse_fields(entry_fields[at].data or b'')
    if gc.encode_fields(wrapper_kids) != (entry_fields[at].data or b''):
        raise UnitTagError('kind-30 wrapper does not re-encode to its own bytes')
    payload_at = next((i for i, k in enumerate(wrapper_kids) if k.number == TAG_PAYLOAD_FIELD and k.wire_type == gc.WIRE_LENGTH), None)
    if payload_at is None:
        raise UnitTagError(f'kind-30 wrapper has no field-{TAG_PAYLOAD_FIELD} payload to edit')
    wrapper_kids[payload_at] = gc.Field(TAG_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=_payload_bytes(refs))
    out = list(entry_fields)
    out[at] = gc.Field(TAG_GROUP, gc.WIRE_LENGTH, data=gc.encode_fields(wrapper_kids))
    return out


def _set_in_body(body: bytes, tag_index: int, *, add: bool) -> tuple[bytes, dict]:
    if tag_index <= 0:
        raise UnitTagError(f'--tag-index {tag_index} is not a positive integer')
    fields = gc.parse_fields(body)
    indices = _tag_indices(fields)
    if len(indices) > 1:
        raise UnitTagError(f'record carries {len(indices)} kind-30 wrappers; refusing to guess which to edit')
    before = _state(body)
    if not indices:
        if not add:
            raise UnitTagError(f'tag index {tag_index} is not present; nothing to remove')
        return (gc.encode_fields(_insert_wrapper(fields, _new_wrapper(tag_index))), {'action': 'add', 'appendedWrapper': True, 'before': before, 'refsCountAfter': 1})
    at = indices[0]
    wrapper_kids = gc.parse_fields(fields[at].data or b'')
    payload = next((k.data or b'' for k in wrapper_kids if k.number == TAG_PAYLOAD_FIELD and k.wire_type == gc.WIRE_LENGTH), None)
    if payload is None:
        raise UnitTagError(f'kind-30 wrapper has no field-{TAG_PAYLOAD_FIELD} payload to edit')
    refs = _payload_refs(payload)
    present = [r['index'] for r in refs]
    if add:
        if tag_index in present:
            raise UnitTagError(f'tag index {tag_index} is already present on this entity ({present}); add is not repeated')
        refs = refs + [_ref_index(_new_ref(tag_index).data)]
    else:
        keep = [r for r in refs if r['index'] != tag_index]
        if len(keep) == len(refs):
            raise UnitTagError(f'tag index {tag_index} is not present; nothing to remove')
        refs = keep
    new_fields = _rewrite_payload(fields, at, refs, drop_wrapper=not refs)
    new_body = gc.encode_fields(new_fields)
    before_fields = gc.parse_fields(body)
    after_fields = gc.parse_fields(new_body)
    if before_fields[:at] != after_fields[:at]:
        raise UnitTagError('a field before the tag wrapper changed; refusing to write')
    if refs:
        if len(before_fields) != len(after_fields):
            raise UnitTagError('record field count changed although the wrapper was kept')
        if before_fields[at + 1:] != after_fields[at + 1:]:
            raise UnitTagError('a field after the tag wrapper changed; refusing to write')
    else:
        if len(after_fields) != len(before_fields) - 1:
            raise UnitTagError('record field count did not drop by exactly one on wrapper removal')
        if before_fields[at + 1:] != after_fields[at:]:
            raise UnitTagError('a field after the removed tag wrapper changed; refusing to write')
    return (new_body, {'action': 'add' if add else 'remove', 'appendedWrapper': False, 'before': before, 'refsCountAfter': len(refs) if refs else 0})


def _edit_record(blob: bytes, entity_id: int, rewrite) -> tuple[bytes, dict]:
    container = ee._level_payload(blob)
    top = gc.parse_fields(container.payload)
    index = ee._table_field(top)
    entries = gc.parse_fields(top[index].data or b'')
    matches = [i for i, e in enumerate(entries) if ee._entry_id(e) == entity_id]
    if not matches:
        raise UnitTagError(f'entity {entity_id} not present in root field 5')
    if len(matches) > 1:
        raise UnitTagError(f'entity {entity_id} appears {len(matches)} times; refusing to guess')
    at = matches[0]
    body = entries[at].data or b''
    new_body, report = rewrite(body)
    check = gc.parse_fields(new_body)
    if not any((f.number == eg.ENTRY_ID_FIELD for f in check)):
        raise UnitTagError('edited record lost its id field')
    entries[at] = gc.Field(ee.ENTITY_ENTRY_FIELD, gc.WIRE_LENGTH, data=new_body)
    top[index] = gc.Field(eg.ENTITY_TABLE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return (ee._rebuild(container, gc.encode_fields(top)), report)
