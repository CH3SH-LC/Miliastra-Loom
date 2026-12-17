from __future__ import annotations
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
NAME_GROUP = 5
NAME_KIND = 1
NAME_PAYLOAD_FIELD = 11
NAME_TEXT_FIELD = 1


class TemplateCreateError(ValueError):
    pass


def _ref_field(donor: eg.EntityRecord, new_id: int) -> gc.Field | None:
    original = next((f for f in donor.fields if f.number == eg.ENTRY_REF_FIELD and f.wire_type == gc.WIRE_LENGTH), None)
    if original is None or donor.ref.get(1) != donor.entity_id:
        return original
    kids = [c for c in gc.parse_fields(original.data or b'') if c.number != 1]
    return gc.Field(eg.ENTRY_REF_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=new_id)] + kids))


def _replace_ref(body: bytes, donor: eg.EntityRecord, new_id: int) -> bytes:
    target = _ref_field(donor, new_id)
    out: list[gc.Field] = []
    for child in gc.parse_fields(body):
        if child.number == eg.ENTRY_REF_FIELD and child.wire_type == gc.WIRE_LENGTH and (target is not None):
            out.append(target)
        else:
            out.append(child)
    return gc.encode_fields(out)


def _rewrite_name(body: bytes, name: str) -> bytes:
    encoded = name.encode('utf-8')
    out: list[gc.Field] = []
    rewritten = 0
    for child in gc.parse_fields(body):
        if child.number != NAME_GROUP or child.wire_type != gc.WIRE_LENGTH:
            out.append(child)
            continue
        wrapper = gc.parse_fields(child.data or b'')
        if not (wrapper and wrapper[0].number == 1 and (wrapper[0].wire_type == gc.WIRE_VARINT) and (wrapper[0].value == NAME_KIND)):
            out.append(child)
            continue
        payload_index = next((i for i, w in enumerate(wrapper) if w.number == NAME_PAYLOAD_FIELD and w.wire_type == gc.WIRE_LENGTH), None)
        if payload_index is None:
            raise TemplateCreateError(f'name wrapper has no payload field {NAME_PAYLOAD_FIELD}')
        payload = gc.parse_fields(wrapper[payload_index].data or b'')
        replaced = False
        new_payload: list[gc.Field] = []
        for p in payload:
            if p.number == NAME_TEXT_FIELD and p.wire_type == gc.WIRE_LENGTH and (not replaced):
                new_payload.append(gc.Field(NAME_TEXT_FIELD, gc.WIRE_LENGTH, data=encoded))
                replaced = True
            else:
                new_payload.append(p)
        if not replaced:
            new_payload.insert(0, gc.Field(NAME_TEXT_FIELD, gc.WIRE_LENGTH, data=encoded))
        wrapper[payload_index] = gc.Field(NAME_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(new_payload))
        out.append(gc.Field(NAME_GROUP, gc.WIRE_LENGTH, data=gc.encode_fields(wrapper)))
        rewritten += 1
    if rewritten != 1:
        raise TemplateCreateError(f'expected exactly one name wrapper (group {NAME_GROUP} kind {NAME_KIND}), found {rewritten}; refusing to write a name no record shape carries')
    return gc.encode_fields(out)


def read_name(record: eg.EntityRecord) -> str | None:
    component = record.component(NAME_GROUP, NAME_KIND)
    if component is None or component.payload is None or component.payload.data is None:
        return None
    for child in gc.parse_fields(component.payload.data):
        if child.number == NAME_TEXT_FIELD and child.wire_type == gc.WIRE_LENGTH:
            return (child.data or b'').decode('utf-8')
    return None


def clone_record(donor: eg.EntityRecord, new_id: int, position: tuple[float, float, float], name: str | None) -> bytes:
    if donor.transform is None:
        raise TemplateCreateError(f'donor record {donor.entity_id} has no transform (entry6/kind1/payload11); the position cannot be written')
    body = ee.build_minimal_record(donor, new_id, position)
    body = _replace_ref(body, donor, new_id)
    if name is not None:
        body = _rewrite_name(body, name)
    return body
