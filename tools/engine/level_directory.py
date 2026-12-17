from __future__ import annotations
from dataclasses import dataclass, field as _field
from gil_container import Container, Field, WIRE_LENGTH, WIRE_VARINT, _all, _first, decode_container, encode_container, encode_fields, parse_fields
ROOT_FIELD_DIRECTORY = 6
ENTRY_FIELD_ID = 1
ENTRY_FIELD_OWNER = 2
ENTRY_FIELD_BODY = 3
OWNER_FIELD_NAME = 1
OWNER_FIELD_TAG = 3
BODY_FIELD_NAME = 1
BODY_FIELD_TYPE = 3
BODY_FIELD_MEMBER = 5
MEMBER_FIELD_GROUP = 1
MEMBER_FIELD_ID = 2
MISSING_ROOT_6 = 'missing-root-6'
MULTIPLE_ROOT_6 = 'multiple-root-6-sections'
ROOT_6_NOT_MESSAGE = 'root-6-not-message'
UNEXPECTED_ROOT_6_FIELD = 'unexpected-root6-field'
ENTRY_NOT_MESSAGE = 'entry-not-message'
MISSING_ENTRY_ID = 'missing-entry-id'
DUPLICATE_ENTRY_FIELD_1 = 'duplicate-entry-field-1'
DUPLICATE_ENTRY_ID = 'duplicate-entry-id'
MALFORMED_MEMBER = 'malformed-member'


@dataclass(frozen=True)
class Member:
    group: int
    member_id: int


@dataclass
class DirectoryEntry:
    index: int
    entry_id: int | None
    owner: str | None
    name: str | None
    type_code: int | None
    members: list[Member] = _field(default_factory=list)
    raw: list[Field] = _field(default_factory=list)


@dataclass(frozen=True)
class Defect:
    code: str
    index: int | None
    detail: str


def _text_of(fields: list[Field], number: int) -> str | None:
    found = _first(fields, number)
    if found is None or found.wire_type != WIRE_LENGTH:
        return None
    try:
        return found.text()
    except UnicodeDecodeError:
        return None


def _scan_section(section: Field) -> tuple[list[DirectoryEntry], list[Defect]]:
    entries: list[DirectoryEntry] = []
    defects: list[Defect] = []
    children = section.children()
    for position, child in enumerate(children):
        if child.number != ENTRY_FIELD_ID:
            defects.append(Defect(UNEXPECTED_ROOT_6_FIELD, position, f'root 6 child at position {position} is field {child.number}, not the field {ENTRY_FIELD_ID} every real entry uses'))
            continue
        if child.wire_type != WIRE_LENGTH:
            defects.append(Defect(ENTRY_NOT_MESSAGE, position, f'entry at position {position} has wire type {child.wire_type}, not a length-delimited message'))
            continue
        parts = child.children()
        id_fields = _all(parts, ENTRY_FIELD_ID)
        entry_id: int | None = None
        if len(id_fields) > 1:
            defects.append(Defect(DUPLICATE_ENTRY_FIELD_1, position, f'entry at position {position} carries {len(id_fields)} field {ENTRY_FIELD_ID} values; the id is ambiguous'))
        elif id_fields:
            entry_id = id_fields[0].value
        owner_field = _first(parts, ENTRY_FIELD_OWNER)
        owner = _text_of(owner_field.children(), OWNER_FIELD_NAME) if owner_field and owner_field.wire_type == WIRE_LENGTH else None
        body_field = _first(parts, ENTRY_FIELD_BODY)
        name: str | None = None
        type_code: int | None = None
        members: list[Member] = []
        if body_field is not None and body_field.wire_type == WIRE_LENGTH:
            body = body_field.children()
            name = _text_of(body, BODY_FIELD_NAME)
            type_field = _first(body, BODY_FIELD_TYPE)
            type_code = type_field.value if type_field and type_field.wire_type == WIRE_VARINT else None
            for member_field in _all(body, BODY_FIELD_MEMBER):
                if member_field.wire_type != WIRE_LENGTH:
                    defects.append(Defect(MALFORMED_MEMBER, position, f'member of entry {position} has wire type {member_field.wire_type}'))
                    continue
                mparts = member_field.children()
                group = _first(mparts, MEMBER_FIELD_GROUP)
                member_id = _first(mparts, MEMBER_FIELD_ID)
                if group is None or member_id is None:
                    defects.append(Defect(MALFORMED_MEMBER, position, f'member of entry {position} lacks field {(MEMBER_FIELD_GROUP if group is None else MEMBER_FIELD_ID)}'))
                    continue
                members.append(Member(group.value or 0, member_id.value or 0))
        entries.append(DirectoryEntry(index=position, entry_id=entry_id, owner=owner, name=name, type_code=type_code, members=members, raw=parts))
    for entry in entries:
        if _all(entry.raw, ENTRY_FIELD_ID):
            continue
        label = f' ({entry.name!r})' if entry.name else ''
        defects.append(Defect(MISSING_ENTRY_ID, entry.index, f'entry at position {entry.index}{label} has no field {ENTRY_FIELD_ID}: a tab with no id'))
    seen: dict[int, int] = {}
    for entry in entries:
        if entry.entry_id is None:
            continue
        if entry.entry_id in seen:
            defects.append(Defect(DUPLICATE_ENTRY_ID, entry.index, f'entry id {entry.entry_id} repeats (first at position {seen[entry.entry_id]}, again at {entry.index})'))
        else:
            seen[entry.entry_id] = entry.index
    return (entries, defects)


def _scan_payload(payload: bytes) -> tuple[list[DirectoryEntry], list[Defect]]:
    defects: list[Defect] = []
    sections = _all(parse_fields(payload), ROOT_FIELD_DIRECTORY)
    if not sections:
        return ([], [Defect(MISSING_ROOT_6, None, f'payload has no field {ROOT_FIELD_DIRECTORY} section')])
    if len(sections) > 1:
        defects.append(Defect(MULTIPLE_ROOT_6, None, f'payload has {len(sections)} field {ROOT_FIELD_DIRECTORY} sections; the real files carry exactly one'))
    section = sections[0]
    if section.wire_type != WIRE_LENGTH:
        defects.append(Defect(ROOT_6_NOT_MESSAGE, None, f'field {ROOT_FIELD_DIRECTORY} has wire type {section.wire_type}, not a length-delimited section'))
        return ([], defects)
    entries, entry_defects = _scan_section(section)
    defects.extend(entry_defects)
    defects.sort(key=lambda d: (d.index if d.index is not None else -1, d.code))
    return (entries, defects)


def build_directory_entry(entry_id: int, name: str, owner: str='root', owner_tag: int=1, type_code: int=2, members: tuple[tuple[int, int], ...]=()) -> Field:
    owner_msg = encode_fields([Field(OWNER_FIELD_NAME, WIRE_LENGTH, data=owner.encode('utf-8')), Field(OWNER_FIELD_TAG, WIRE_VARINT, value=owner_tag)])
    body_fields = [Field(BODY_FIELD_NAME, WIRE_LENGTH, data=name.encode('utf-8')), Field(BODY_FIELD_TYPE, WIRE_VARINT, value=type_code)]
    for group, member_id in members:
        body_fields.append(Field(BODY_FIELD_MEMBER, WIRE_LENGTH, data=encode_fields([Field(MEMBER_FIELD_GROUP, WIRE_VARINT, value=group), Field(MEMBER_FIELD_ID, WIRE_VARINT, value=member_id)])))
    parts = encode_fields([Field(ENTRY_FIELD_ID, WIRE_VARINT, value=entry_id), Field(ENTRY_FIELD_OWNER, WIRE_LENGTH, data=owner_msg), Field(ENTRY_FIELD_BODY, WIRE_LENGTH, data=encode_fields(body_fields))])
    return Field(ENTRY_FIELD_ID, WIRE_LENGTH, data=parts)
