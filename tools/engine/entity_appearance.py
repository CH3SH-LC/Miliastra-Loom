from __future__ import annotations
import struct
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
APPEARANCE_GROUP = 6
APPEARANCE_KIND = 22
APPEARANCE_PAYLOAD_FIELD = 32
PAYLOAD_ENABLED = 1
PAYLOAD_MAIN_COLOR = 3
PAYLOAD_OPACITY = 4
PAYLOAD_NODE_GRAPH_COLOR = 5
PAYLOAD_BLEND_MODE = 6
SAMPLE_NODE_GRAPH_COLOR = 16777215
SAMPLE_BLEND_MODE = 6700
SAMPLE_OPACITY = 100.0
COLOR_MAX = 4294967295


class AppearanceError(ee.EntityEditError):
    pass


def parse_color(text: str) -> int:
    raw = text.strip()
    if raw[:2].lower() == '0x':
        raw = raw[2:]
    elif raw[:1] == '#':
        raw = raw[1:]
    if not raw:
        raise AppearanceError(f'colour {text!r} is empty')
    try:
        value = int(raw, 16)
    except ValueError as exc:
        raise AppearanceError(f'colour {text!r} is not hexadecimal: {exc}') from exc
    if value > COLOR_MAX:
        raise AppearanceError(f'colour {text!r} exceeds 0xFFFFFFFF')
    if len(raw) != 8:
        raise AppearanceError(f'colour {text!r} must be exactly eight hex digits (AARRGGBB)')
    return value


def _wrapper_kind(wrapper: gc.Field) -> int | None:
    if wrapper.wire_type != gc.WIRE_LENGTH or wrapper.data is None:
        return None
    kids = gc.parse_fields(wrapper.data)
    if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT):
        return kids[0].value
    return None


def _appearance_indices(entry_fields: list[gc.Field]) -> list[int]:
    return [i for i, f in enumerate(entry_fields) if f.number == APPEARANCE_GROUP and _wrapper_kind(f) == APPEARANCE_KIND]


def _payload_of(wrapper: gc.Field) -> bytes:
    kids = gc.parse_fields(wrapper.data or b'')
    payloads = [c for c in kids if c.number != 1]
    if len(payloads) != 1 or payloads[0].number != APPEARANCE_PAYLOAD_FIELD:
        raise AppearanceError(f'appearance wrapper payload fields are {[c.number for c in payloads]}, expected exactly [{APPEARANCE_PAYLOAD_FIELD}]')
    if payloads[0].wire_type != gc.WIRE_LENGTH:
        raise AppearanceError(f'appearance wrapper field {APPEARANCE_PAYLOAD_FIELD} is not a message')
    return payloads[0].data or b''


def _float32_bytes(value: float) -> bytes:
    return struct.pack('<f', value)


def as_float32(value: float) -> float:
    return struct.unpack('<f', struct.pack('<f', value))[0]


def _read_float32(child: gc.Field) -> float:
    return struct.unpack('<f', (child.value or 0).to_bytes(4, 'little'))[0]


def _color_bytes(value: int) -> gc.Field:
    return gc.Field(PAYLOAD_MAIN_COLOR, gc.WIRE_VARINT, value=value)


def _opacity_bytes(value: float) -> gc.Field:
    raw = _float32_bytes(value)
    return gc.Field(PAYLOAD_OPACITY, gc.WIRE_32BIT, value=int.from_bytes(raw, 'little'))


def _new_payload(color: int, opacity: float, enabled: bool) -> bytes:
    fields: list[gc.Field] = []
    if enabled:
        fields.append(gc.Field(PAYLOAD_ENABLED, gc.WIRE_VARINT, value=1))
    fields.append(_color_bytes(color))
    fields.append(_opacity_bytes(opacity))
    fields.append(gc.Field(PAYLOAD_NODE_GRAPH_COLOR, gc.WIRE_VARINT, value=SAMPLE_NODE_GRAPH_COLOR))
    fields.append(gc.Field(PAYLOAD_BLEND_MODE, gc.WIRE_VARINT, value=SAMPLE_BLEND_MODE))
    return gc.encode_fields(fields)


def _set_in_payload(payload: bytes, color: int, opacity: float | None, enabled: bool) -> bytes:
    fields = gc.parse_fields(payload)
    seen_color = sum((1 for f in fields if f.number == PAYLOAD_MAIN_COLOR))
    seen_opacity = sum((1 for f in fields if f.number == PAYLOAD_OPACITY))
    if seen_color > 1 or seen_opacity > 1:
        raise AppearanceError(f'appearance payload carries f3 {seen_color}x and f4 {seen_opacity}x; refusing to guess which value is live')
    for f in fields:
        if f.number == PAYLOAD_MAIN_COLOR and f.wire_type != gc.WIRE_VARINT:
            raise AppearanceError('appearance payload f3 is not a varint')
        if f.number == PAYLOAD_OPACITY and f.wire_type != gc.WIRE_32BIT:
            raise AppearanceError('appearance payload f4 is not a fixed32 float')
    out: list[gc.Field] = []
    replaced_color = False
    replaced_opacity = False
    for f in fields:
        if f.number == PAYLOAD_MAIN_COLOR:
            out.append(_color_bytes(color))
            replaced_color = True
        elif f.number == PAYLOAD_OPACITY:
            if opacity is not None:
                out.append(_opacity_bytes(opacity))
                replaced_opacity = True
            else:
                out.append(f)
        else:
            out.append(f)
    if not replaced_color:
        _insert_ascending(out, _color_bytes(color))
    if opacity is not None and (not replaced_opacity):
        _insert_ascending(out, _opacity_bytes(opacity))
    if enabled:
        _set_enabled(out)
    return gc.encode_fields(out)


def _insert_ascending(fields: list[gc.Field], new_field: gc.Field) -> None:
    for i, f in enumerate(fields):
        if f.number > new_field.number:
            fields.insert(i, new_field)
            return
    fields.append(new_field)


def _set_enabled(fields: list[gc.Field]) -> None:
    for i, f in enumerate(fields):
        if f.number == PAYLOAD_ENABLED:
            fields[i] = gc.Field(PAYLOAD_ENABLED, gc.WIRE_VARINT, value=1)
            return
    fields.insert(0, gc.Field(PAYLOAD_ENABLED, gc.WIRE_VARINT, value=1))


def _set_in_body(body: bytes, color: int, opacity: float | None, enabled: bool) -> bytes:
    fields = gc.parse_fields(body)
    indices = _appearance_indices(fields)
    if len(indices) > 1:
        raise AppearanceError(f'record carries {len(indices)} kind-22 wrappers; refusing to guess which to edit')
    if not indices:
        payload = _new_payload(color, SAMPLE_OPACITY if opacity is None else opacity, enabled)
        wrapper = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=APPEARANCE_KIND), gc.Field(APPEARANCE_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=payload)])
        new_field = gc.Field(APPEARANCE_GROUP, gc.WIRE_LENGTH, data=wrapper)
        at = max((i for i, f in enumerate(fields) if f.number == APPEARANCE_GROUP), default=None)
        if at is None:
            at = next((i for i, f in enumerate(fields) if f.number > APPEARANCE_GROUP), len(fields)) - 1
        fields.insert(at + 1, new_field)
        return gc.encode_fields(fields)
    at = indices[0]
    wrapper_fields = gc.parse_fields(fields[at].data or b'')
    out: list[gc.Field] = []
    replaced = False
    for child in wrapper_fields:
        if child.number == APPEARANCE_PAYLOAD_FIELD:
            if child.wire_type != gc.WIRE_LENGTH:
                raise AppearanceError('appearance wrapper field 32 is not a message')
            out.append(gc.Field(APPEARANCE_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=_set_in_payload(child.data or b'', color, opacity, enabled)))
            replaced = True
        else:
            out.append(child)
    if not replaced:
        out.append(gc.Field(APPEARANCE_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=_new_payload(color, SAMPLE_OPACITY if opacity is None else opacity, enabled)))
    fields[at] = gc.Field(APPEARANCE_GROUP, gc.WIRE_LENGTH, data=gc.encode_fields(out))
    return gc.encode_fields(fields)


def _edit_record(blob: bytes, entity_id: int, rewrite) -> tuple[bytes, dict]:
    container = ee._level_payload(blob)
    top = gc.parse_fields(container.payload)
    index = ee._table_field(top)
    entries = gc.parse_fields(top[index].data or b'')
    matches = [i for i, e in enumerate(entries) if ee._entry_id(e) == entity_id]
    if not matches:
        raise AppearanceError(f'entity {entity_id} not present in root field 5')
    if len(matches) > 1:
        raise AppearanceError(f'entity {entity_id} appears {len(matches)} times; refusing to guess')
    at = matches[0]
    body = entries[at].data or b''
    before = _appearance_state(body)
    new_body = rewrite(body)
    check = gc.parse_fields(new_body)
    if not any((f.number == eg.ENTRY_ID_FIELD for f in check)):
        raise AppearanceError('edited record lost its id field')
    entries[at] = gc.Field(ee.ENTITY_ENTRY_FIELD, gc.WIRE_LENGTH, data=new_body)
    top[index] = gc.Field(eg.ENTITY_TABLE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return (ee._rebuild(container, gc.encode_fields(top)), {'before': before})


def _appearance_state(body: bytes) -> dict:
    fields = gc.parse_fields(body)
    indices = _appearance_indices(fields)
    if not indices:
        return {'present': False, 'enabled': None, 'color': None, 'colorHex': None, 'opacity': None, 'nodeGraphColor': None, 'blendMode': None, 'payloadHex': None}
    if len(indices) > 1:
        raise AppearanceError(f'record carries {len(indices)} kind-22 wrappers')
    payload = _payload_of(fields[indices[0]])
    state = {'present': True, 'enabled': None, 'color': None, 'colorHex': None, 'opacity': None, 'nodeGraphColor': None, 'blendMode': None, 'payloadHex': payload.hex()}
    for child in gc.parse_fields(payload):
        if child.number == PAYLOAD_ENABLED and child.wire_type == gc.WIRE_VARINT:
            state['enabled'] = child.value
        elif child.number == PAYLOAD_MAIN_COLOR and child.wire_type == gc.WIRE_VARINT:
            state['color'] = child.value
            state['colorHex'] = f'0x{child.value:08X}'
        elif child.number == PAYLOAD_OPACITY and child.wire_type == gc.WIRE_32BIT:
            state['opacity'] = _read_float32(child)
        elif child.number == PAYLOAD_NODE_GRAPH_COLOR and child.wire_type == gc.WIRE_VARINT:
            state['nodeGraphColor'] = child.value
        elif child.number == PAYLOAD_BLEND_MODE and child.wire_type == gc.WIRE_VARINT:
            state['blendMode'] = child.value
    return state
