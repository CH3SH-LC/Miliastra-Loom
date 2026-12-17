from __future__ import annotations
import hashlib
import struct
from dataclasses import dataclass, field as _dc_field
from gil_container import SUBTYPE_LEVEL, WIRE_32BIT, WIRE_LENGTH, WIRE_VARINT, Container, ContainerError, Field, Level, decode_container, encode_container, encode_fields, parse_fields, read_level


class TerrainError(ValueError):
    pass
FIELD_TERRAIN_LIST = 7
TERRAIN_FIELD_ID = 1
TERRAIN_FIELD_NAME = 2
TERRAIN_FIELD_TRANSFORM = 3
TERRAIN_FIELD_CELL = 4
CELL_FIELD_COORD = 1
CELL_FIELD_VALUE = 2
CELL_FIELD_MATERIAL = 3
CELL_FIELD_WATER = 4
CELL_FIELD_PATH = 5
CELL_FIELD_SLOPE = 6
CELL_COLUMNS = {CELL_FIELD_COORD: 'coord', CELL_FIELD_VALUE: 'height', CELL_FIELD_MATERIAL: 'material', CELL_FIELD_WATER: 'waterType', CELL_FIELD_PATH: 'path', CELL_FIELD_SLOPE: 'slope'}
_NAME_TEXT_FIELD = 1
GRID_MIN = 100
GRID_MAX = 119
GRID_SIDE = 20
CELLS_PER_TERRAIN = GRID_SIDE * GRID_SIDE


def _first(fields: list[Field], number: int) -> Field | None:
    for f in fields:
        if f.number == number:
            return f
    return None


def _all(fields: list[Field], number: int) -> list[Field]:
    return [f for f in fields if f.number == number]


def _varint(field: Field | None) -> int | None:
    if field is None or field.wire_type != WIRE_VARINT:
        return None
    return field.value


@dataclass(frozen=True)
class TerrainCell:
    x: int
    y: int
    coord: int
    value: int | None
    raw: tuple[Field, ...] = ()

    def __str__(self) -> str:
        return f'({self.x},{self.y})=[{self.coord:#x}]->{self.value}'


@dataclass
class Terrain:
    terrain_id: int | None
    name: str
    cells: dict[tuple[int, int], int | None] = _dc_field(default_factory=dict)
    transform: tuple[float, float, float] | None = None
    cell_fields: dict[tuple[int, int], TerrainCell] = _dc_field(default_factory=dict)
    raw: list[Field] = _dc_field(default_factory=list)

    @property
    def bounds(self) -> tuple[int, int, int, int] | None:
        if not self.cells:
            return None
        xs = [x for x, _ in self.cells]
        ys = [y for _, y in self.cells]
        return (min(xs), min(ys), max(xs), max(ys))

    def value_counts(self) -> dict[int | None, int]:
        counts: dict[int | None, int] = {}
        for v in self.cells.values():
            counts[v] = counts.get(v, 0) + 1
        return counts

    def describe(self) -> str:
        if not self.cells:
            grid = '0 cells'
        else:
            mnx, mny, mxx, mxy = self.bounds
            grid = f'{len(self.cells)} cells, x {mnx}..{mxx}, y {mny}..{mxy}'
        counts = ', '.join((f'{v}×{n}' for v, n in sorted(self.value_counts().items(), key=lambda kv: (kv[0] is None, kv[0]))))
        origin = '' if self.transform is None else f', transform {self.transform}'
        return f'terrain {self.name!r} (id {self.terrain_id}): {grid}; values {{{counts}}}{origin}'


@dataclass
class TerrainFields:
    level_id: int
    terrain_id: int | None = None
    name: str = ''
    cells: dict[tuple[int, int], int | None] = _dc_field(default_factory=dict)
    transform: tuple[float, float, float] | None = None
    terrains: tuple[Terrain, ...] = ()
    raw: list[Field] = _dc_field(default_factory=list)
    raw_field7: Field | None = None

    @property
    def cell_count(self) -> int:
        return len(self.cells)

    def describe(self) -> str:
        if not self.terrains:
            return f'level {self.level_id}: field 7 present but holds no terrain'
        parts = [f'level {self.level_id}: {len(self.terrains)} terrain(s)']
        parts.extend(('  ' + t.describe() for t in self.terrains))
        return '\n'.join(parts)

    def __str__(self) -> str:
        return self.describe()


def _decode_name(field: Field | None) -> str:
    if field is None or field.wire_type != WIRE_LENGTH or field.data is None:
        return ''
    inner = _first(parse_fields(field.data), _NAME_TEXT_FIELD)
    if inner is None:
        try:
            return field.data.decode('utf-8')
        except UnicodeDecodeError:
            return ''
    return inner.data.decode('utf-8') if inner.data is not None else ''


def _decode_transform(field: Field | None) -> tuple[float, float, float] | None:
    if field is None or field.wire_type != WIRE_LENGTH or field.data is None:
        return None
    holder = _first(parse_fields(field.data), TERRAIN_FIELD_ID)
    if holder is None or holder.data is None:
        return None
    floats: list[float] = [struct.unpack('<f', f.value.to_bytes(4, 'little'))[0] for f in parse_fields(holder.data) if f.wire_type == WIRE_32BIT and f.value is not None]
    if len(floats) < 3:
        return None
    return (floats[0], floats[1], floats[2])


def _decode_cell(field: Field) -> TerrainCell:
    parts = parse_fields(field.data or b'')
    coord = _varint(_first(parts, CELL_FIELD_COORD))
    if coord is None:
        raise TerrainError('terrain cell has no field 1 coordinate')
    value = _varint(_first(parts, CELL_FIELD_VALUE))
    return TerrainCell(x=coord >> 16, y=coord & 65535, coord=coord, value=value, raw=tuple(parts))


def _decode_terrain(field: Field) -> Terrain:
    parts = parse_fields(field.data or b'')
    cells: dict[tuple[int, int], int | None] = {}
    cell_fields: dict[tuple[int, int], TerrainCell] = {}
    for cell_field in _all(parts, TERRAIN_FIELD_CELL):
        cell = _decode_cell(cell_field)
        key = (cell.x, cell.y)
        cells[key] = cell.value
        cell_fields[key] = cell
    return Terrain(terrain_id=_varint(_first(parts, TERRAIN_FIELD_ID)), name=_decode_name(_first(parts, TERRAIN_FIELD_NAME)), cells=cells, transform=_decode_transform(_first(parts, TERRAIN_FIELD_TRANSFORM)), cell_fields=cell_fields, raw=parts)


def _find_terrain_field(raw: list[Field]) -> Field | None:
    f7 = _first(raw, FIELD_TERRAIN_LIST)
    if f7 is None:
        return None
    if f7.wire_type != WIRE_LENGTH:
        raise TerrainError(f'field {FIELD_TERRAIN_LIST} is wire type {f7.wire_type}, expected length-delimited ({WIRE_LENGTH})')
    return f7


def terrain_fields_of(level: Level, label: str | None=None) -> TerrainFields:
    f7 = _find_terrain_field(level.raw)
    if f7 is None:
        who = label or f'level {level.level_id}'
        raise TerrainError(f'{who}: no field {FIELD_TERRAIN_LIST} -- this level carries no terrain (top-level fields: {sorted((f.number for f in level.raw))})')
    child_fields = parse_fields(f7.data or b'')
    terrains = tuple((_decode_terrain(tf) for tf in _all(child_fields, TERRAIN_FIELD_ID)))
    primary = terrains[0] if terrains else None
    return TerrainFields(level_id=level.level_id, terrain_id=primary.terrain_id if primary else None, name=primary.name if primary else '', cells=dict(primary.cells) if primary else {}, transform=primary.transform if primary else None, terrains=terrains, raw=child_fields, raw_field7=f7)
DEFAULT_CELL_VALUE = 1


def default_cells(value: int=DEFAULT_CELL_VALUE) -> dict[tuple[int, int], int]:
    return {(x, y): value for x in range(GRID_MIN, GRID_MAX + 1) for y in range(GRID_MIN, GRID_MAX + 1)}


def _require_grid_cell(x: int, y: int) -> None:
    if isinstance(x, bool) or isinstance(y, bool) or (not isinstance(x, int)) or (not isinstance(y, int)):
        raise TerrainError(f'cell coordinates must be ints, got ({x!r}, {y!r})')
    if not (GRID_MIN <= x <= GRID_MAX and GRID_MIN <= y <= GRID_MAX):
        raise TerrainError(f'cell ({x},{y}) is outside the writable grid {GRID_MIN}..{GRID_MAX} (both axes); refusing rather than inventing a cell no real file carries')


def _require_value(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise TerrainError(f'cell value must be a non-negative int, got {value!r}')


def _float32_bits(value: float) -> int:
    return int.from_bytes(struct.pack('<f', value), 'little')


def _cell_field(cell: TerrainCell, value: int | None) -> Field:
    parts: list[Field] = []
    replaced = False
    for f in cell.raw:
        if f.number == CELL_FIELD_VALUE:
            replaced = True
            if value is not None:
                parts.append(Field(CELL_FIELD_VALUE, WIRE_VARINT, value=value))
        else:
            parts.append(f)
    if not replaced and value is not None:
        parts.append(Field(CELL_FIELD_VALUE, WIRE_VARINT, value=value))
    return Field(TERRAIN_FIELD_CELL, WIRE_LENGTH, data=encode_fields(parts))


def _new_cell_field(x: int, y: int, value: int) -> Field:
    coord = x << 16 | y
    return Field(TERRAIN_FIELD_CELL, WIRE_LENGTH, data=encode_fields([Field(CELL_FIELD_COORD, WIRE_VARINT, value=coord), Field(CELL_FIELD_VALUE, WIRE_VARINT, value=value)]))


def encode_terrain(terrain: Terrain) -> bytes:
    parts: list[Field] = []
    seen: set[tuple[int, int]] = set()
    for f in terrain.raw:
        if f.number == TERRAIN_FIELD_CELL and f.wire_type == WIRE_LENGTH and (f.data is not None):
            cell = _decode_cell(f)
            key = (cell.x, cell.y)
            seen.add(key)
            if key not in terrain.cells:
                continue
            new_value = terrain.cells[key]
            parts.append(f if new_value == cell.value else _cell_field(cell, new_value))
        else:
            parts.append(f)
    for key in sorted(terrain.cells):
        if key not in seen:
            parts.append(_new_cell_field(key[0], key[1], terrain.cells[key]))
    return encode_fields(parts)


def _terrain_entry(terrain: Terrain) -> Field:
    return Field(TERRAIN_FIELD_ID, WIRE_LENGTH, data=encode_terrain(terrain))


def _terrain_parts(terrain: Terrain) -> list[Field]:
    parts: list[Field] = []
    if terrain.terrain_id is not None:
        parts.append(Field(TERRAIN_FIELD_ID, WIRE_VARINT, value=terrain.terrain_id))
    if terrain.name:
        parts.append(Field(TERRAIN_FIELD_NAME, WIRE_LENGTH, data=encode_fields([Field(_NAME_TEXT_FIELD, WIRE_LENGTH, data=terrain.name.encode('utf-8'))])))
    if terrain.transform is not None:
        tx, ty, tz = terrain.transform
        points = encode_fields([Field(1, WIRE_32BIT, value=_float32_bits(tx)), Field(2, WIRE_32BIT, value=_float32_bits(ty)), Field(3, WIRE_32BIT, value=_float32_bits(tz))])
        parts.append(Field(TERRAIN_FIELD_TRANSFORM, WIRE_LENGTH, data=encode_fields([Field(TERRAIN_FIELD_ID, WIRE_LENGTH, data=points)])))
    for x, y in sorted(terrain.cells):
        parts.append(_new_cell_field(x, y, terrain.cells[x, y]))
    return parts


def add_terrain(level_fields: list[Field], terrain_id: int | None=None, name: str='', transform: tuple[float, float, float] | None=None, cells: dict[tuple[int, int], int] | None=None) -> Terrain:
    if not isinstance(level_fields, list):
        raise TerrainError(f'add_terrain takes a list of Fields (a Level.raw), not {type(level_fields).__name__}')
    if cells is None:
        cells = default_cells()
    checked: dict[tuple[int, int], int] = {}
    for (x, y), value in cells.items():
        _require_grid_cell(x, y)
        _require_value(value)
        checked[x, y] = value
    terrain = Terrain(terrain_id=terrain_id, name=name, cells=checked, transform=transform)
    terrain.raw = _terrain_parts(terrain)
    entry = _terrain_entry(terrain)
    for i, f in enumerate(level_fields):
        if f.number == FIELD_TERRAIN_LIST and f.wire_type == WIRE_LENGTH:
            children = parse_fields(f.data or b'')
            children.append(entry)
            level_fields[i] = Field(FIELD_TERRAIN_LIST, WIRE_LENGTH, data=encode_fields(children))
            break
    else:
        level_fields.append(Field(FIELD_TERRAIN_LIST, WIRE_LENGTH, data=encode_fields([entry])))
    return terrain


def to_level_bytes(level: Level) -> bytes:
    if not isinstance(level, Level):
        raise TerrainError(f'to_level_bytes takes a Level object, not {type(level).__name__}; this writer returns bytes and never writes a path')
    payload = encode_fields(level.raw)
    return encode_container(Container(subtype=SUBTYPE_LEVEL, payload=payload))


def _level_from_blob(blob: bytes) -> Level:
    root = parse_fields(decode_container(blob).payload)
    return Level(level_id=0, name='', raw=root)


def _terrain_entry_fields(fields: TerrainFields) -> list[Field]:
    return [f for f in fields.raw if f.number == TERRAIN_FIELD_ID and f.wire_type == WIRE_LENGTH]


def terrain_digests(blob: bytes) -> list[str]:
    info = terrain_fields_of(_level_from_blob(blob), label='<blob>')
    return [hashlib.sha256(encode_fields([e])).hexdigest() for e in _terrain_entry_fields(info)]
