from __future__ import annotations
import struct
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
SOUND_GROUP = 5
SOUND_KIND = 47
SOUND_PAYLOAD_FIELD = 57
SOUND_LIST_FIELD = 1
SOUND_ENTRY_FIELD = 2
ENTRY_SOUND_ID_FIELD = 1
ENTRY_DISTANCE_FIELDS = (2, 6)
ENTRY_CONST_FIELDS = ((4, 1), (5, 1))


class SoundError(ee.EntityEditError):
    pass


def f32(value: int) -> float:
    return struct.unpack('<f', (value & 4294967295).to_bytes(4, 'little'))[0]


def f32_bits(value: float) -> int:
    return int.from_bytes(struct.pack('<f', value), 'little')


def _wrapper_kind(wrapper: gc.Field) -> int | None:
    if wrapper.wire_type != gc.WIRE_LENGTH or wrapper.data is None:
        return None
    kids = gc.parse_fields(wrapper.data)
    if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT):
        return kids[0].value
    return None


def _sound_indices(entry_fields: list[gc.Field]) -> list[int]:
    return [i for i, f in enumerate(entry_fields) if f.number == SOUND_GROUP and _wrapper_kind(f) == SOUND_KIND]


def _entry_ids(body: bytes) -> list[dict]:
    fields = gc.parse_fields(body)
    out: list[dict] = []
    for index in _sound_indices(fields):
        wrapper_kids = gc.parse_fields(fields[index].data or b'')
        payload = next((k.data or b'' for k in wrapper_kids if k.number == SOUND_PAYLOAD_FIELD and k.wire_type == gc.WIRE_LENGTH), None)
        if payload is None:
            raise SoundError(f'kind-47 wrapper has no field {SOUND_PAYLOAD_FIELD} payload')
        payload_kids = gc.parse_fields(payload)
        lists = [k for k in payload_kids if k.number == SOUND_LIST_FIELD and k.wire_type == gc.WIRE_LENGTH]
        if len(lists) != 1:
            raise SoundError(f'sound payload carries {len(lists)} field-{SOUND_LIST_FIELD} messages; need exactly 1')
        list_kids = gc.parse_fields(lists[0].data or b'')
        for slot, member in enumerate(list_kids):
            if member.number != SOUND_ENTRY_FIELD:
                raise SoundError(f'sound list field {slot} is field {member.number}, expected {SOUND_ENTRY_FIELD}')
            entry_fields = gc.parse_fields(member.data or b'')
            sound_id = next((f.value for f in entry_fields if f.number == ENTRY_SOUND_ID_FIELD and f.wire_type == gc.WIRE_VARINT), None)
            floats = {f.number: f32(f.value or 0) for f in entry_fields if f.wire_type == gc.WIRE_32BIT}
            consts = {f.number: f.value for f in entry_fields if f.wire_type == gc.WIRE_VARINT and f.number in [c[0] for c in ENTRY_CONST_FIELDS]}
            out.append({'slot': slot, 'soundId': sound_id, 'floats': {str(k): v for k, v in sorted(floats.items())}, 'consts': {str(k): v for k, v in sorted(consts.items())}, 'entryHex': member.data.hex() if member.data else ''})
    return out


def _state(body: bytes) -> dict:
    fields = gc.parse_fields(body)
    indices = _sound_indices(fields)
    if not indices:
        return {'present': False, 'entries': [], 'payloadHex': None}
    if len(indices) > 1:
        raise SoundError(f'record carries {len(indices)} kind-47 wrappers')
    payload = next((k.data or b'' for k in gc.parse_fields(fields[indices[0]].data or b'') if k.number == SOUND_PAYLOAD_FIELD), None)
    return {'present': True, 'entries': _entry_ids(body), 'payloadHex': payload.hex() if payload is not None else None}


def _encode_entry(fields: list[gc.Field]) -> bytes:
    return gc.encode_fields(fields)


def _rewrite_entry(entry: bytes, slot: int, sound_id: int | None, distance: float | None) -> tuple[bytes, dict]:
    fields = gc.parse_fields(entry)
    if gc.encode_fields(fields) != entry:
        raise SoundError(f'sound entry {slot} does not re-encode to its own bytes; refusing to edit a message this encoder does not reproduce exactly')
    have_varint = [f.number for f in fields if f.number == ENTRY_SOUND_ID_FIELD and f.wire_type == gc.WIRE_VARINT]
    if not have_varint:
        raise SoundError(f'sound entry {slot} has no field-{ENTRY_SOUND_ID_FIELD} varint')
    if len(have_varint) > 1:
        raise SoundError(f'sound entry {slot} carries field 1 more than once')
    present_floats = {f.number for f in fields if f.wire_type == gc.WIRE_32BIT}
    if distance is not None:
        missing = [n for n in ENTRY_DISTANCE_FIELDS if n not in present_floats]
        if missing:
            raise SoundError(f'sound entry {slot} has no float field(s) {missing}; this primitive replaces observed fields, it does not invent new ones')
        for number, want in ENTRY_CONST_FIELDS:
            got = next((f.value for f in fields if f.number == number and f.wire_type == gc.WIRE_VARINT), None)
            if got is not None and got != want:
                raise SoundError(f'sound entry {slot} field {number} is {got}, not the sample constant {want}; refusing to edit a shape that disagrees')
    out: list[gc.Field] = []
    for f in fields:
        if f.number == ENTRY_SOUND_ID_FIELD and sound_id is not None:
            out.append(gc.Field(ENTRY_SOUND_ID_FIELD, gc.WIRE_VARINT, value=sound_id))
        elif distance is not None and f.wire_type == gc.WIRE_32BIT and (f.number in ENTRY_DISTANCE_FIELDS):
            out.append(gc.Field(f.number, gc.WIRE_32BIT, value=f32_bits(distance)))
        else:
            out.append(f)
    new = _encode_entry(out)
    written: list[int] = []
    if sound_id is not None:
        written.append(ENTRY_SOUND_ID_FIELD)
    if distance is not None:
        written.extend(ENTRY_DISTANCE_FIELDS)
    before_fields = gc.parse_fields(entry)
    after_fields = gc.parse_fields(new)
    if len(before_fields) != len(after_fields):
        raise SoundError(f'sound entry {slot} changed field count after the edit')
    for old, now in zip(before_fields, after_fields):
        if now.number in written and now.number == old.number:
            continue
        if (old.number, old.wire_type, old.value, old.data) != (now.number, now.wire_type, now.value, now.data):
            raise SoundError(f'sound entry {slot} field {old.number} changed although it was not requested; refusing to write')
    return (new, {'fieldsWritten': written, 'entryHexAfter': new.hex()})


def _new_entry(sound_id: int, distance: float) -> bytes:
    return gc.encode_fields([gc.Field(ENTRY_SOUND_ID_FIELD, gc.WIRE_VARINT, value=sound_id), gc.Field(2, gc.WIRE_32BIT, value=f32_bits(distance)), gc.Field(4, gc.WIRE_VARINT, value=1), gc.Field(5, gc.WIRE_VARINT, value=1), gc.Field(6, gc.WIRE_32BIT, value=f32_bits(distance))])


def _new_wrapper(sound_id: int, distance: float) -> gc.Field:
    list_message = gc.encode_fields([gc.Field(SOUND_ENTRY_FIELD, gc.WIRE_LENGTH, data=_new_entry(sound_id, distance))])
    payload = gc.encode_fields([gc.Field(SOUND_LIST_FIELD, gc.WIRE_LENGTH, data=list_message)])
    wrapper = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=SOUND_KIND), gc.Field(SOUND_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=payload)])
    return gc.Field(SOUND_GROUP, gc.WIRE_LENGTH, data=wrapper)


def _set_in_body(body: bytes, slot: int, sound_id: int | None, distance: float | None) -> tuple[bytes, dict]:
    fields = gc.parse_fields(body)
    indices = _sound_indices(fields)
    if len(indices) > 1:
        raise SoundError(f'record carries {len(indices)} kind-47 wrappers; refusing to guess which to edit')
    if not indices:
        if sound_id is None:
            raise SoundError('record has no kind-47 wrapper; nothing to set')
        if distance is None:
            raise SoundError('record has no kind-47 wrapper; appending one needs an explicit --distance because no sample proves the UI default')
        fields.append(_new_wrapper(sound_id, distance))
        return (gc.encode_fields(fields), {'appended': True, 'panel': None})
    at = indices[0]
    wrapper_kids = gc.parse_fields(fields[at].data or b'')
    payload_at = next((i for i, k in enumerate(wrapper_kids) if k.number == SOUND_PAYLOAD_FIELD and k.wire_type == gc.WIRE_LENGTH), None)
    if payload_at is None:
        raise SoundError(f'kind-47 wrapper has no field-{SOUND_PAYLOAD_FIELD} payload to edit')
    payload_kids = gc.parse_fields(wrapper_kids[payload_at].data or b'')
    list_at = [i for i, k in enumerate(payload_kids) if k.number == SOUND_LIST_FIELD and k.wire_type == gc.WIRE_LENGTH]
    if len(list_at) != 1:
        raise SoundError(f'sound payload carries {len(list_at)} field-{SOUND_LIST_FIELD} messages; need exactly 1')
    list_kids = gc.parse_fields(payload_kids[list_at[0]].data or b'')
    entries = [i for i, k in enumerate(list_kids) if k.number == SOUND_ENTRY_FIELD]
    if slot >= len(entries):
        raise SoundError(f"--slot {slot} is outside this entity's {len(entries)} sound entry/entries")
    target = entries[slot]
    report = _rewrite_entry(list_kids[target].data or b'', slot, sound_id, distance)
    list_kids[target] = gc.Field(SOUND_ENTRY_FIELD, gc.WIRE_LENGTH, data=report[0])
    payload_kids[list_at[0]] = gc.Field(SOUND_LIST_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(list_kids))
    wrapper_kids[payload_at] = gc.Field(SOUND_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(payload_kids))
    fields[at] = gc.Field(SOUND_GROUP, gc.WIRE_LENGTH, data=gc.encode_fields(wrapper_kids))
    return (gc.encode_fields(fields), {'appended': False, **report[1]})


def _edit_record(blob: bytes, entity_id: int, rewrite) -> tuple[bytes, dict]:
    container = ee._level_payload(blob)
    top = gc.parse_fields(container.payload)
    index = ee._table_field(top)
    entries = gc.parse_fields(top[index].data or b'')
    matches = [i for i, e in enumerate(entries) if ee._entry_id(e) == entity_id]
    if not matches:
        raise SoundError(f'entity {entity_id} not present in root field 5')
    if len(matches) > 1:
        raise SoundError(f'entity {entity_id} appears {len(matches)} times; refusing to guess')
    at = matches[0]
    body = entries[at].data or b''
    before = _state(body)
    new_body, report = rewrite(body)
    check = gc.parse_fields(new_body)
    if not any((f.number == eg.ENTRY_ID_FIELD for f in check)):
        raise SoundError('edited record lost its id field')
    after = _state(new_body)
    entries[at] = gc.Field(ee.ENTITY_ENTRY_FIELD, gc.WIRE_LENGTH, data=new_body)
    top[index] = gc.Field(eg.ENTITY_TABLE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return (ee._rebuild(container, gc.encode_fields(top)), {'before': before, 'after': after, 'report': report})
