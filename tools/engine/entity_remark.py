from __future__ import annotations
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
REMARK_GROUP = 5
REMARK_KIND = 13
REMARK_PAYLOAD_FIELD = 22
REMARK_TEXT_FIELD = 1
REMARK_SENTINEL_FIELD = 4
REMARK_SENTINEL_VALUE = 4294967295


class RemarkError(ee.EntityEditError):
    pass


def _wrapper_kind(wrapper: gc.Field) -> int | None:
    if wrapper.wire_type != gc.WIRE_LENGTH or wrapper.data is None:
        return None
    kids = gc.parse_fields(wrapper.data)
    if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT):
        return kids[0].value
    return None


def _remark_indices(entry_fields: list[gc.Field]) -> list[int]:
    return [i for i, f in enumerate(entry_fields) if f.number == REMARK_GROUP and _wrapper_kind(f) == REMARK_KIND]


def _payload_text(payload: bytes) -> str | None:
    for child in gc.parse_fields(payload):
        if child.number == REMARK_TEXT_FIELD:
            if child.wire_type != gc.WIRE_LENGTH:
                raise RemarkError(f'remark payload field 1 is wire type {child.wire_type}, not a string')
            return (child.data or b'').decode('utf-8')
    return None


def _new_payload(text: str) -> bytes:
    return gc.encode_fields([gc.Field(REMARK_TEXT_FIELD, gc.WIRE_LENGTH, data=text.encode('utf-8')), gc.Field(REMARK_SENTINEL_FIELD, gc.WIRE_VARINT, value=REMARK_SENTINEL_VALUE)])


def _rewrite_payload(payload: bytes, text: str) -> bytes:
    fields = gc.parse_fields(payload)
    out: list[gc.Field] = []
    replaced = False
    for child in fields:
        if child.number == REMARK_TEXT_FIELD:
            if child.wire_type != gc.WIRE_LENGTH:
                raise RemarkError(f'remark payload field 1 is wire type {child.wire_type}, not a string')
            if replaced:
                raise RemarkError('remark payload carries field 1 more than once')
            out.append(gc.Field(REMARK_TEXT_FIELD, gc.WIRE_LENGTH, data=text.encode('utf-8')))
            replaced = True
        else:
            out.append(child)
    if not replaced:
        out.insert(0, gc.Field(REMARK_TEXT_FIELD, gc.WIRE_LENGTH, data=text.encode('utf-8')))
    return gc.encode_fields(out)


def _set_in_body(body: bytes, text: str) -> bytes:
    fields = gc.parse_fields(body)
    indices = _remark_indices(fields)
    if len(indices) > 1:
        raise RemarkError(f'record carries {len(indices)} kind-13 wrappers; refusing to guess which to edit')
    if not indices:
        payload = _new_payload(text)
        wrapper = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=REMARK_KIND), gc.Field(REMARK_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=payload)])
        new_field = gc.Field(REMARK_GROUP, gc.WIRE_LENGTH, data=wrapper)
        at = max((i for i, f in enumerate(fields) if f.number == REMARK_GROUP), default=None)
        if at is None:
            at = next((i for i, f in enumerate(fields) if f.number > REMARK_GROUP), len(fields)) - 1
        fields.insert(at + 1, new_field)
        return gc.encode_fields(fields)
    at = indices[0]
    wrapper_fields = gc.parse_fields(fields[at].data or b'')
    out: list[gc.Field] = []
    replaced = False
    for child in wrapper_fields:
        if child.number == REMARK_PAYLOAD_FIELD:
            if child.wire_type != gc.WIRE_LENGTH:
                raise RemarkError(f'remark wrapper field {REMARK_PAYLOAD_FIELD} is not a message')
            out.append(gc.Field(REMARK_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=_rewrite_payload(child.data or b'', text)))
            replaced = True
        else:
            out.append(child)
    if not replaced:
        out.append(gc.Field(REMARK_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=_new_payload(text)))
    fields[at] = gc.Field(REMARK_GROUP, gc.WIRE_LENGTH, data=gc.encode_fields(out))
    return gc.encode_fields(fields)


def _clear_in_body(body: bytes) -> bytes:
    fields = gc.parse_fields(body)
    indices = _remark_indices(fields)
    if not indices:
        raise RemarkError('record carries no kind-13 remark wrapper; nothing to clear')
    if len(indices) > 1:
        raise RemarkError(f'record carries {len(indices)} kind-13 wrappers; refusing to guess which to clear')
    del fields[indices[0]]
    return gc.encode_fields(fields)


def _edit_record(blob: bytes, entity_id: int, rewrite) -> tuple[bytes, dict]:
    container = ee._level_payload(blob)
    top = gc.parse_fields(container.payload)
    index = ee._table_field(top)
    entries = gc.parse_fields(top[index].data or b'')
    matches = [i for i, e in enumerate(entries) if ee._entry_id(e) == entity_id]
    if not matches:
        raise RemarkError(f'entity {entity_id} not present in root field 5')
    if len(matches) > 1:
        raise RemarkError(f'entity {entity_id} appears {len(matches)} times; refusing to guess')
    at = matches[0]
    body = entries[at].data or b''
    before = _remark_state(body)
    new_body = rewrite(body)
    check = gc.parse_fields(new_body)
    if not any((f.number == eg.ENTRY_ID_FIELD for f in check)):
        raise RemarkError('edited record lost its id field')
    after = _remark_state(new_body)
    entries[at] = gc.Field(ee.ENTITY_ENTRY_FIELD, gc.WIRE_LENGTH, data=new_body)
    top[index] = gc.Field(eg.ENTITY_TABLE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return (ee._rebuild(container, gc.encode_fields(top)), {'before': before, 'after': after})


def _remark_state(body: bytes) -> dict:
    fields = gc.parse_fields(body)
    indices = _remark_indices(fields)
    if not indices:
        return {'present': False, 'text': None, 'payloadHex': None}
    if len(indices) > 1:
        raise RemarkError(f'record carries {len(indices)} kind-13 wrappers')
    wrapper_fields = gc.parse_fields(fields[indices[0]].data or b'')
    payload = next((w.data or b'' for w in wrapper_fields if w.number == REMARK_PAYLOAD_FIELD and w.wire_type == gc.WIRE_LENGTH), None)
    if payload is None:
        return {'present': True, 'text': None, 'payloadHex': None}
    return {'present': True, 'text': _payload_text(payload), 'payloadHex': payload.hex()}
