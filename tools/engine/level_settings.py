from __future__ import annotations
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from gil_container import Container, Field, WIRE_32BIT, WIRE_LENGTH, WIRE_VARINT, decode_container, encode_container, encode_fields, parse_fields
LEVEL_FIELD_SETTINGS = 11
VEC3_FIELDS = (1, 2, 3)
NAME_FIELD = 501
LEVEL_REF_MIN = 1073741824
PART_BASIC = 1
PART_FACTIONS = 2
PART_SPAWN = 3
PART_PRESET = 5
PART_MEMBERS = 6


class LevelSettingsError(ValueError):
    pass


def float32(field_value: int) -> float:
    return struct.unpack('<f', struct.pack('<I', field_value & 4294967295))[0]


def parse_vec3(data: bytes) -> Optional['Vec3']:
    fields = parse_fields(data)
    if len(fields) != 3:
        return None
    if [f.number for f in fields] != list(VEC3_FIELDS):
        return None
    if any((f.wire_type != WIRE_32BIT for f in fields)):
        return None
    return Vec3(x=float32(fields[0].value or 0), y=float32(fields[1].value or 0), z=float32(fields[2].value or 0), raw=data)


@dataclass(frozen=True)
class Vec3:
    x: float
    y: float
    z: float
    raw: bytes

    def __str__(self) -> str:
        return f'({self.x:g}, {self.y:g}, {self.z:g})'


@dataclass
class BasicSettings:
    extent: Optional[Vec3] = None
    custom_range_bytes: bytes = b''
    integers: dict[int, int] = field(default_factory=dict)
    floats: dict[int, float] = field(default_factory=dict)
    raw: list[Field] = field(default_factory=list)

    def reencode(self) -> bytes:
        return encode_fields(self.raw)


@dataclass
class Faction:
    name: str
    index: int
    ui_mark: str
    raw: bytes = b''


@dataclass
class NamedRecord:
    name: Optional[str]
    level_ref: Optional[int]
    site_field: int
    raw: bytes = b''


@dataclass
class PlayerSlots:
    indices: list[int]
    count: Optional[int]
    raw: bytes = b''


@dataclass(frozen=True)
class Span:
    number: int
    wire_type: int
    key_offset: int
    value_start: int
    value_end: int


def find_field_spans(buf: bytes) -> list[Span]:
    spans: list[Span] = []
    pos = 0
    n = len(buf)
    while pos < n:
        key_offset = pos
        key, pos = _read_varint(buf, pos)
        number, wire_type = (key >> 3, key & 7)
        if number == 0:
            raise LevelSettingsError(f'field number 0 at offset {pos}')
        if wire_type == WIRE_VARINT:
            value_start = pos
            _, pos = _read_varint(buf, pos)
            spans.append(Span(number, wire_type, key_offset, value_start, pos))
        elif wire_type == WIRE_LENGTH:
            length, pos = _read_varint(buf, pos)
            value_start = pos
            if pos + length > n:
                raise LevelSettingsError(f'field {number} claims {length} bytes, only {n - pos} left')
            pos += length
            spans.append(Span(number, wire_type, key_offset, value_start, pos))
        elif wire_type == WIRE_32BIT:
            value_start = pos
            if pos + 4 > n:
                raise LevelSettingsError(f'field {number} truncated 32-bit value')
            pos += 4
            spans.append(Span(number, wire_type, key_offset, value_start, pos))
        elif wire_type == 1:
            value_start = pos
            if pos + 8 > n:
                raise LevelSettingsError(f'field {number} truncated 64-bit value')
            pos += 8
            spans.append(Span(number, wire_type, key_offset, value_start, pos))
        else:
            raise LevelSettingsError(f'field {number} has reserved wire type {wire_type}')
    return spans


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(buf):
            raise LevelSettingsError('varint runs off the end of the buffer')
        byte = buf[pos]
        pos += 1
        result |= (byte & 127) << shift
        if not byte & 128:
            return (result, pos)
        shift += 7
        if shift > 63:
            raise LevelSettingsError('varint longer than 10 bytes')


def _first(fields: list[Field], number: int) -> Optional[Field]:
    for f in fields:
        if f.number == number:
            return f
    return None


def _all(fields: list[Field], number: int) -> list[Field]:
    return [f for f in fields if f.number == number]


def _text(f: Optional[Field]) -> Optional[str]:
    if f is None or f.wire_type != WIRE_LENGTH or f.data is None:
        return None
    try:
        return f.data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def _packed_varints(data: bytes) -> list[int]:
    out: list[int] = []
    pos = 0
    try:
        while pos < len(data):
            value, pos = _read_varint(data, pos)
            out.append(value)
    except LevelSettingsError:
        return []
    return out


def _walk_named_records(data: bytes, site: int) -> list[NamedRecord]:
    records: list[NamedRecord] = []
    for child in parse_fields(data):
        if child.wire_type != WIRE_LENGTH or child.data is None:
            continue
        grand = parse_fields(child.data)
        name = _text(_first(grand, NAME_FIELD))
        if name is None:
            continue
        level_ref = None
        for g in grand:
            if g.wire_type == WIRE_VARINT and (g.value or 0) >= LEVEL_REF_MIN:
                level_ref = g.value
                break
        records.append(NamedRecord(name=name, level_ref=level_ref, site_field=site, raw=child.data))
    return records


@dataclass
class LevelSettings:
    present: bool
    level_id: int
    payload: bytes = b''
    key_offset: Optional[int] = None
    value_start: Optional[int] = None
    value_end: Optional[int] = None
    data: Optional[bytes] = None
    fields: list[Field] = field(default_factory=list)
    basic: Optional[BasicSettings] = None
    factions: list[Faction] = field(default_factory=list)
    preset_points: list[NamedRecord] = field(default_factory=list)
    player_slots: Optional[PlayerSlots] = None
    raw_parts: dict[int, list[bytes]] = field(default_factory=dict)

    def reencode(self) -> bytes:
        return encode_fields(parse_fields(self.payload))

    def reencode_settings(self) -> Optional[bytes]:
        if self.data is None:
            return None
        return encode_fields(parse_fields(self.data))

    @property
    def extent(self) -> Optional[Vec3]:
        return self.basic.extent if self.basic else None

    def describe(self) -> str:
        lines: list[str] = []
        size = len(self.data) if self.data else 0
        state = 'present, %d bytes' % size if self.present else 'ABSENT'
        lines.append(f'level {self.level_id}: field {LEVEL_FIELD_SETTINGS} {state}')
        if not self.present:
            lines.append('  - a freshly-registered / placeholder level carries no field 11:')
            lines.append('    the editor writes it only once level settings exist.')
            lines.append('  - therefore this level exposes NO scene-range value.')
            return '\n'.join(lines)
        lines.append(f'  key at payload[{self.key_offset}], value payload[{self.value_start}:{self.value_end}]')
        lines.append(f'  parts: {sorted((f.number for f in self.fields))}')
        if self.extent is not None:
            lines.append('  extent candidate (field 11 > 1 > 1), 3 x fixed32 LE floats:')
            lines.append(f'    {self.extent}   bytes={self.extent.raw.hex()}')
            lines.append('    NOT PROVEN to be 运行后场景生效范围: the triple is (100,100,100) in every .gil that carries field 11, so it')
            lines.append('    never tracks an edit; it could be a derived terrain size.')
        else:
            lines.append('  extent candidate: ABSENT (field 11 > 1 > 1 did not decode as three fixed32 floats)')
        if self.basic is not None:
            if self.basic.custom_range_bytes == b'':
                lines.append('  field 11 > 1 > 2 is present but EMPTY (0 bytes) -- consistent with an unused 自定义范围, unproven')
            ints = ', '.join((f'{k}={v}' for k, v in sorted(self.basic.integers.items())))
            flts = ', '.join((f'{k}={v:g}' for k, v in sorted(self.basic.floats.items())))
            lines.append(f'  basic integers: {ints}')
            lines.append(f'  basic floats  : {flts}')
        if self.factions:
            lines.append(f'  factions ({len(self.factions)}):')
            for fac in self.factions:
                lines.append(f'    [{fac.index}] {fac.name!r} ui={fac.ui_mark!r}')
        if self.preset_points:
            lines.append(f'  preset-point records ({len(self.preset_points)}):')
            for rec in self.preset_points:
                lines.append(f'    under field {rec.site_field}: name={rec.name!r} level_ref={rec.level_ref}')
            lines.append('    NOTE: a preset-point record may carry a coordinate POINT in its own field 2 (field 11 > 5 > 1 > 2), which this decoder does not read. The spawn / terrain-origin coordinate (-547.5,-2.5,-547.5) is a different value, in TOP-LEVEL field 7 (field7 > 1 > 3 > 1).')
        if self.player_slots is not None:
            lines.append(f'  player slots (field 11 > 6): indices={self.player_slots.indices} count={self.player_slots.count}')
        lines.append('  cannot establish from these bytes: the field number of 运行后场景生效范围; whether a range box is a size, a half-extent, or a radius; and whether field 11 > 1 > 2 is 自定义范围.')
        return '\n'.join(lines)


def parse_level_settings(payload: bytes, level_id: int) -> LevelSettings:
    top = parse_fields(payload)
    spans = {s.number: s for s in find_field_spans(payload)}
    f11 = _first(top, LEVEL_FIELD_SETTINGS)
    if f11 is None or f11.wire_type != WIRE_LENGTH or f11.data is None:
        return LevelSettings(present=False, level_id=level_id, payload=payload)
    span = spans.get(LEVEL_FIELD_SETTINGS)
    children = parse_fields(f11.data)
    settings = LevelSettings(present=True, level_id=level_id, payload=payload, key_offset=span.key_offset if span else None, value_start=span.value_start if span else None, value_end=span.value_end if span else None, data=f11.data, fields=children)
    basic = _first(children, PART_BASIC)
    if basic is not None and basic.wire_type == WIRE_LENGTH and (basic.data is not None):
        basic_fields = parse_fields(basic.data)
        extent = None
        custom_range = b''
        for child in basic_fields:
            if child.number == 1 and child.wire_type == WIRE_LENGTH and (child.data is not None):
                extent = parse_vec3(child.data)
            elif child.number == 2 and child.wire_type == WIRE_LENGTH:
                custom_range = child.data or b''
        settings.basic = BasicSettings(extent=extent, custom_range_bytes=custom_range, integers={c.number: c.value or 0 for c in basic_fields if c.wire_type == WIRE_VARINT}, floats={c.number: float32(c.value or 0) for c in basic_fields if c.wire_type == WIRE_32BIT}, raw=basic_fields)
    factions = _first(children, PART_FACTIONS)
    if factions is not None and factions.wire_type == WIRE_LENGTH and (factions.data is not None):
        for entry in _all(parse_fields(factions.data), 1):
            if entry.wire_type != WIRE_LENGTH or entry.data is None:
                continue
            parts = parse_fields(entry.data)
            settings.factions.append(Faction(name=_text(_first(parts, 1)) or '', index=(_first(parts, 2).value if _first(parts, 2) else 0) or 0, ui_mark=_text(_first(parts, 3)) or '', raw=entry.data))
    for site in (PART_SPAWN, PART_PRESET):
        holder = _first(children, site)
        if holder is not None and holder.wire_type == WIRE_LENGTH and (holder.data is not None):
            settings.preset_points.extend(_walk_named_records(holder.data, site))
    members = _first(children, PART_MEMBERS)
    if members is not None and members.wire_type == WIRE_LENGTH and (members.data is not None):
        for entry in _all(parse_fields(members.data), 1):
            if entry.wire_type != WIRE_LENGTH or entry.data is None:
                continue
            parts = parse_fields(entry.data)
            list_field = _first(parts, 4)
            if list_field is None or list_field.wire_type != WIRE_LENGTH:
                continue
            settings.player_slots = PlayerSlots(indices=_packed_varints(list_field.data or b''), count=_first(parts, 502).value if _first(parts, 502) else None, raw=entry.data)
    for child in children:
        if child.wire_type == WIRE_LENGTH:
            settings.raw_parts.setdefault(child.number, []).append(child.data or b'')
    return settings


def read_level_settings(path: Path) -> LevelSettings:
    payload = decode_container(path.read_bytes()).payload
    try:
        level_id = int(Path(path).stem)
    except ValueError:
        level_id = 0
    return parse_level_settings(payload, level_id)


def _vec3_bytes(x: float, y: float, z: float) -> bytes:
    return encode_fields([Field(number, WIRE_32BIT, value=struct.unpack('<I', struct.pack('<f', value))[0]) for number, value in zip(VEC3_FIELDS, (x, y, z))])


def _replace_message_child(fields: list[Field], number: int, data: bytes) -> bytes:
    out: list[Field] = []
    replaced = 0
    for f in fields:
        if f.number == number and f.wire_type == WIRE_LENGTH:
            out.append(Field(number, WIRE_LENGTH, data=data))
            replaced += 1
        else:
            out.append(f)
    if replaced != 1:
        raise LevelSettingsError(f'expected exactly one length-delimited field {number}, found {replaced}')
    return encode_fields(out)


def replace_extent(settings: LevelSettings, x: float, y: float, z: float) -> bytes:
    if not settings.present or settings.data is None:
        raise LevelSettingsError('field 11 is absent: there is no extent to replace')
    if settings.basic is None or settings.extent is None:
        raise LevelSettingsError('field 11 > 1 > 1 did not decode as a three-fixed32 vector')
    basic = _replace_message_child(settings.basic.raw, 1, _vec3_bytes(x, y, z))
    settings_data = _replace_message_child(settings.fields, PART_BASIC, basic)
    return _replace_message_child(parse_fields(settings.payload), LEVEL_FIELD_SETTINGS, settings_data)
