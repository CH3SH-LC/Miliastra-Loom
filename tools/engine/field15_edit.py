from __future__ import annotations
import hashlib
from dataclasses import dataclass
import template_edit as te
from gil_container import WIRE_LENGTH, WIRE_VARINT, Container, Field, decode_container, encode_container, encode_fields, parse_fields
FIELD15 = 15
ENTRY_ID_FIELD = 1
ENTRY_KIND_FIELD = 2
ENTRY_BLOCK_FIELD = 4
BLOCK_COMPONENT_FIELD = 1
Field15Error = te.TemplateEditError


@dataclass(frozen=True)
class Record:
    index: int
    record_id: int
    f2: int | None
    body: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    @property
    def byte_len(self) -> int:
        return len(self.body)


@dataclass(frozen=True)
class Field15Edit:
    blob: bytes
    operation: str
    record_id: int
    index: int
    size_before: int
    size_after: int
    table_len_before: int
    table_len_after: int
    record_count_before: int
    record_count_after: int
    record_len_before: int
    record_len_after: int
    added_bytes: bytes = b''
    removed_bytes: bytes = b''
    old_payload_bytes: bytes = b''
    new_payload_bytes: bytes = b''

    @property
    def byte_delta(self) -> int:
        return self.size_after - self.size_before

    @property
    def record_delta(self) -> int:
        return self.record_len_after - self.record_len_before

    @property
    def table_delta(self) -> int:
        return self.table_len_after - self.table_len_before


def _table_index(root: list[Field]) -> int:
    idx = [i for i, f in enumerate(root) if f.number == FIELD15]
    if not idx:
        raise Field15Error('level payload has no root field 15 (template store)')
    if len(idx) > 1:
        raise Field15Error(f'root field 15 appears {len(idx)} times -- refusing to guess which is the store')
    return idx[0]


def _split(blob: bytes) -> tuple[Container, list[Field], int]:
    container = decode_container(blob)
    if container.subtype != 2:
        raise Field15Error(f'container subtype {container.subtype} is not a level (2)')
    root = parse_fields(container.payload)
    return (container, root, _table_index(root))


def _reencode(container: Container, root: list[Field]) -> bytes:
    return encode_container(Container(subtype=container.subtype, payload=encode_fields(root), version=container.version, magic=container.magic, trailer=container.trailer))


def read_records(blob: bytes) -> list[Record]:
    return [Record(index=t.index, record_id=t.template_id, f2=t.kind, body=t.entry_bytes) for t in te.read_templates(blob)]


def _build_entry(record_id: int, f2: int | None, name: str | None, component_kind: int | None, payload: bytes, payload_field: int | None, blocks: tuple[Field, ...]) -> bytes:
    fields: list[Field] = [Field(ENTRY_ID_FIELD, WIRE_VARINT, value=record_id)]
    if f2 is not None:
        fields.append(Field(ENTRY_KIND_FIELD, WIRE_VARINT, value=f2))
    if name is not None:
        fields.append(te.build_name_block(name))
    fields.extend(blocks)
    if component_kind is not None or payload:
        if component_kind is None:
            raise Field15Error("a payload needs component_kind (the block's field-1 value); pass component_kind=<kind>")
        fields.append(te.build_block(component_kind, payload, payload_field))
    return encode_fields(fields)


def append_record(blob: bytes, record_id: int, f2: int | None=None, payload: bytes=b'', *, component_kind: int | None=None, name: str | None=None, payload_field: int | None=None, blocks: tuple[Field, ...]=(), entry: bytes | None=None) -> Field15Edit:
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id < 1:
        raise Field15Error(f'record id must be a positive int, got {record_id!r}')
    if entry is None:
        entry = _build_entry(record_id, f2, name, component_kind, payload, payload_field, blocks)
    edit = te.add_template(blob, record_id, entry=entry)
    count = sum((1 for r in read_records(edit.blob) if r.record_id == record_id))
    if count > 1:
        raise Field15Error(f'template id {record_id} already present -- refusing to duplicate')
    if count != 1:
        raise Field15Error(f'template id {record_id} present {count} times after append -- refusing')
    return Field15Edit(blob=edit.blob, operation='append', record_id=record_id, index=edit.entry_count_before, size_before=len(blob), size_after=len(edit.blob), table_len_before=edit.table_len_before, table_len_after=edit.table_len_after, record_count_before=edit.entry_count_before, record_count_after=edit.entry_count_after, record_len_before=0, record_len_after=len(entry), added_bytes=edit.added_bytes)


def _locate_wrapper(children: list[Field], record_id: int) -> int:
    found: list[int] = []
    for i, ch in enumerate(children):
        if ch.number != ENTRY_ID_FIELD or ch.wire_type != WIRE_LENGTH or (not ch.data):
            continue
        if te.entry_id(parse_fields(ch.data)) == record_id:
            found.append(i)
    if not found:
        raise Field15Error(f'template id {record_id} not present in root field 15')
    if len(found) > 1:
        raise Field15Error(f'template id {record_id} appears {len(found)} times -- refusing to guess which')
    return found[0]


def replace_record_payload(blob: bytes, record_id: int, payload: bytes, *, block_index: int=-1, payload_field: int | None=None) -> Field15Edit:
    container, root, ti = _split(blob)
    table_value = root[ti].data or b''
    before = te.read_templates(blob)
    count_before = len(before)
    children = parse_fields(table_value)
    widx = _locate_wrapper(children, record_id)
    body = children[widx].data or b''
    body_fields = parse_fields(body)
    block_positions = [j for j, f in enumerate(body_fields) if f.number == ENTRY_BLOCK_FIELD and f.wire_type == WIRE_LENGTH]
    if not block_positions:
        raise Field15Error(f'template id {record_id} has no field 4 component block to replace')
    bi = block_index + len(block_positions) if block_index < 0 else block_index
    if not 0 <= bi < len(block_positions):
        raise Field15Error(f'block_index {block_index} out of range 0..{len(block_positions) - 1} for template id {record_id}')
    block = body_fields[block_positions[bi]]
    kids = parse_fields(block.data or b'')
    if not kids or kids[0].number != BLOCK_COMPONENT_FIELD:
        raise Field15Error(f'template id {record_id} block {bi} has no {{1: kind}} tag -- cannot locate its payload')
    block_kind = kids[0].value
    pay_i = next((k for k, f in enumerate(kids) if f.number != BLOCK_COMPONENT_FIELD and f.wire_type == WIRE_LENGTH), None)
    if pay_i is not None:
        pf = kids[pay_i].number
        if payload_field is not None and payload_field != pf:
            raise Field15Error(f'template id {record_id} block {bi} carries payload field {pf}, not the requested {payload_field}')
        old_payload = kids[pay_i].data or b''
        kids[pay_i] = Field(pf, WIRE_LENGTH, data=bytes(payload))
    else:
        if payload_field is None:
            payload_field = te.payload_field_for(block_kind)
        old_payload = b''
        kids.append(Field(payload_field, WIRE_LENGTH, data=bytes(payload)))
    body_fields[block_positions[bi]] = Field(ENTRY_BLOCK_FIELD, WIRE_LENGTH, data=encode_fields(kids))
    new_body = encode_fields(body_fields)
    children[widx] = Field(ENTRY_ID_FIELD, WIRE_LENGTH, data=new_body)
    new_table = encode_fields(children)
    root[ti] = Field(FIELD15, WIRE_LENGTH, data=new_table)
    new_blob = _reencode(container, root)
    after = te.read_templates(new_blob)
    return Field15Edit(blob=new_blob, operation='replace-payload', record_id=record_id, index=next((t.index for t in after if t.template_id == record_id)), size_before=len(blob), size_after=len(new_blob), table_len_before=len(table_value), table_len_after=len(encode_fields(children)), record_count_before=count_before, record_count_after=len(after), record_len_before=len(body), record_len_after=len(new_body), old_payload_bytes=old_payload, new_payload_bytes=bytes(payload))
