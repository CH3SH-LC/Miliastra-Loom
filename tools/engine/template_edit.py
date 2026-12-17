from __future__ import annotations
from dataclasses import dataclass, field as dc_field
from gil_container import WIRE_LENGTH, WIRE_VARINT, Container, Field, decode_container, encode_container, encode_fields, parse_fields
TEMPLATE_TABLE_FIELD = 15
ENTRY_ID_FIELD = 1
ENTRY_KIND_FIELD = 2
ENTRY_BLOCK_FIELD = 4
BLOCK_COMPONENT_FIELD = 1
NAME_BLOCK_KIND = 1
NAME_PAYLOAD_FIELD = 11
NAME_TEXT_FIELD = 1
ID_TYPE_SHIFT = 22
ID_TYPE_OFFSET = 256
BLOCK_PAYLOAD_FIELDS: dict[int, int] = {1: 11, 8: 16, 9: 17, 10: 18, 11: 19, 12: 20, 24: 33, 25: 34, 26: 35, 27: 36, 42: 55, 43: 51, 48: 58, 51: 61, 70: 75, 101: 90, 102: 91}


class TemplateEditError(ValueError):
    pass


def id_type(template_id: int) -> int:
    return (template_id >> ID_TYPE_SHIFT) - ID_TYPE_OFFSET


def entry_id(entry_fields: list[Field]) -> int | None:
    f = next((c for c in entry_fields if c.number == ENTRY_ID_FIELD), None)
    return f.value if f is not None else None


def payload_field_for(kind: int) -> int:
    try:
        return BLOCK_PAYLOAD_FIELDS[kind]
    except KeyError:
        raise TemplateEditError(f'kind {kind} has no measured payload field; pass payload_field explicitly') from None


@dataclass(frozen=True)
class Template:
    index: int
    template_id: int
    kind: int | None
    name: str | None
    entry_bytes: bytes
    fields: list[Field] = dc_field(default_factory=list, compare=False)

    @property
    def id_type(self) -> int:
        return id_type(self.template_id)

    @property
    def component_kinds(self) -> tuple[int, ...]:
        out = []
        for f in self.fields:
            if f.number != ENTRY_BLOCK_FIELD or f.wire_type != WIRE_LENGTH:
                continue
            kids = parse_fields(f.data or b'')
            if kids and kids[0].number == BLOCK_COMPONENT_FIELD:
                out.append(kids[0].value or 0)
        return tuple(out)


@dataclass(frozen=True)
class TemplateEdit:
    blob: bytes
    template_id: int
    added_bytes: bytes
    entry_bytes: bytes
    table_len_before: int
    table_len_after: int
    entry_count_before: int
    entry_count_after: int

    @property
    def byte_delta(self) -> int:
        return len(self.added_bytes)

    @property
    def table_delta(self) -> int:
        return self.table_len_after - self.table_len_before


def build_name_block(name: str) -> Field:
    payload = Field(NAME_TEXT_FIELD, WIRE_LENGTH, data=name.encode('utf-8'))
    return Field(ENTRY_BLOCK_FIELD, WIRE_LENGTH, data=encode_fields([Field(BLOCK_COMPONENT_FIELD, WIRE_VARINT, value=NAME_BLOCK_KIND), Field(NAME_PAYLOAD_FIELD, WIRE_LENGTH, data=encode_fields([payload]))]))


def build_block(kind: int, payload: bytes=b'', payload_field: int | None=None) -> Field:
    if kind < 1:
        raise TemplateEditError(f'kind must be positive, got {kind}')
    if payload_field is None:
        payload_field = payload_field_for(kind)
    if payload_field < 1 or payload_field == BLOCK_COMPONENT_FIELD:
        raise TemplateEditError(f'payload field must be >1, got {payload_field}')
    return Field(ENTRY_BLOCK_FIELD, WIRE_LENGTH, data=encode_fields([Field(BLOCK_COMPONENT_FIELD, WIRE_VARINT, value=kind), Field(payload_field, WIRE_LENGTH, data=payload)]))


def minimal_entry_bytes(template_id: int) -> bytes:
    if template_id < 1:
        raise TemplateEditError(f'template id must be positive, got {template_id}')
    return encode_fields([Field(ENTRY_ID_FIELD, WIRE_VARINT, value=template_id)])


def build_entry(template_id: int, kind: int | None=None, name: str | None=None, blocks: tuple[Field, ...]=()) -> bytes:
    if template_id < 1:
        raise TemplateEditError(f'template id must be positive, got {template_id}')
    fields: list[Field] = [Field(ENTRY_ID_FIELD, WIRE_VARINT, value=template_id)]
    if kind is not None:
        fields.append(Field(ENTRY_KIND_FIELD, WIRE_VARINT, value=kind))
    if name is not None:
        fields.append(build_name_block(name))
    fields.extend(blocks)
    return encode_fields(fields)


def clone_entry(entry: bytes, template_id: int | None=None, name: str | None=None) -> bytes:
    fields = parse_fields(entry)
    out: list[Field] = []
    for f in fields:
        if f.number == ENTRY_ID_FIELD and f.wire_type == WIRE_VARINT and (template_id is not None):
            out.append(Field(ENTRY_ID_FIELD, WIRE_VARINT, value=template_id))
        elif name is not None and f.number == ENTRY_BLOCK_FIELD and (f.wire_type == WIRE_LENGTH):
            kids = parse_fields(f.data or b'')
            if kids and kids[0].number == BLOCK_COMPONENT_FIELD and (kids[0].value == NAME_BLOCK_KIND):
                out.append(build_name_block(name))
            else:
                out.append(f)
        else:
            out.append(f)
    return encode_fields(out)


def _table_index(root: list[Field]) -> int:
    idx = [i for i, f in enumerate(root) if f.number == TEMPLATE_TABLE_FIELD]
    if not idx:
        raise TemplateEditError('level payload has no root field 15 (template table)')
    if len(idx) > 1:
        raise TemplateEditError(f'root field 15 appears {len(idx)} times -- refusing to guess which is the table')
    return idx[0]


def _decode_entries(table_value: bytes) -> list[Field]:
    return [f for f in parse_fields(table_value) if f.number == ENTRY_ID_FIELD]


def _entry_name(entry_fields: list[Field]) -> str | None:
    for f in entry_fields:
        if f.number != ENTRY_BLOCK_FIELD or f.wire_type != WIRE_LENGTH:
            continue
        kids = parse_fields(f.data or b'')
        if not kids or kids[0].number != BLOCK_COMPONENT_FIELD or kids[0].value != NAME_BLOCK_KIND:
            continue
        for payload in kids[1:]:
            if payload.wire_type != WIRE_LENGTH:
                continue
            for text in parse_fields(payload.data or b''):
                if text.number == NAME_TEXT_FIELD and text.wire_type == WIRE_LENGTH:
                    try:
                        return (text.data or b'').decode('utf-8')
                    except UnicodeDecodeError:
                        return None
    return None


def read_templates(blob: bytes) -> list[Template]:
    container = decode_container(blob)
    if container.subtype != 2:
        raise TemplateEditError(f'container subtype {container.subtype} is not a level (2)')
    root = parse_fields(container.payload)
    table = root[_table_index(root)]
    out: list[Template] = []
    for index, e in enumerate(_decode_entries(table.data or b'')):
        entry_fields = parse_fields(e.data or b'')
        eid = entry_id(entry_fields)
        kindf = next((c for c in entry_fields if c.number == ENTRY_KIND_FIELD), None)
        out.append(Template(index=index, template_id=eid if eid is not None else 0, kind=kindf.value if kindf else None, name=_entry_name(entry_fields), entry_bytes=e.data or b'', fields=entry_fields))
    return out


def add_template(blob: bytes, template_id: int, entry: bytes | None=None) -> TemplateEdit:
    container = decode_container(blob)
    if container.subtype != 2:
        raise TemplateEditError(f'container subtype {container.subtype} is not a level (2)')
    root = parse_fields(container.payload)
    ti = _table_index(root)
    table_value = root[ti].data or b''
    existing = _decode_entries(table_value)
    for wrapper in existing:
        if entry_id(parse_fields(wrapper.data or b'')) == template_id:
            raise TemplateEditError(f'template id {template_id} already present -- refusing to duplicate')
    body = entry if entry is not None else minimal_entry_bytes(template_id)
    body_fields = parse_fields(body)
    idf = next((f for f in body_fields if f.number == ENTRY_ID_FIELD), None)
    if idf is None or idf.value != template_id:
        raise TemplateEditError(f"entry body's field 1 ({(idf.value if idf else None)}) != template_id {template_id}")
    new_table = table_value + encode_fields([Field(ENTRY_ID_FIELD, WIRE_LENGTH, data=body)])
    root[ti] = Field(TEMPLATE_TABLE_FIELD, WIRE_LENGTH, data=new_table)
    new_blob = _encode_container(container, encode_fields(root))
    return TemplateEdit(blob=new_blob, template_id=template_id, added_bytes=new_table[len(table_value):], entry_bytes=body, table_len_before=len(table_value), table_len_after=len(new_table), entry_count_before=len(existing), entry_count_after=len(_decode_entries(new_table)))


def _encode_container(container: Container, payload: bytes) -> bytes:
    return encode_container(Container(subtype=container.subtype, payload=payload, version=container.version, magic=container.magic, trailer=container.trailer))
