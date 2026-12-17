from __future__ import annotations
import terrain_height as th
terrain = th.terrain
g = th.g
FIELD_TERRAIN_LIST = terrain.FIELD_TERRAIN_LIST
TERRAIN_FIELD_ID = terrain.TERRAIN_FIELD_ID
TERRAIN_FIELD_TRANSFORM = terrain.TERRAIN_FIELD_TRANSFORM
TERRAIN_FIELD_CELL = terrain.TERRAIN_FIELD_CELL
CELL_FIELD_COORD = terrain.CELL_FIELD_COORD
GRID_MIN = terrain.GRID_MIN
GRID_MAX = terrain.GRID_MAX
GRID_SIDE = terrain.GRID_SIDE
CELLS_PER_TERRAIN = terrain.CELLS_PER_TERRAIN
DEFAULT_CELL_VALUE = terrain.DEFAULT_CELL_VALUE
DEFAULT_NAME = '地形02'


class CreateError(th.HeightError):
    pass


def _varint_bytes(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 127
        value >>= 7
        if value:
            out.append(byte | 128)
        else:
            out.append(byte)
            return bytes(out)


def field7_of(blob: bytes) -> g.Field:
    roots = g.parse_fields(g.decode_container(blob).payload)
    found = [f for f in roots if f.number == FIELD_TERRAIN_LIST and f.wire_type == g.WIRE_LENGTH]
    if not found:
        raise CreateError('level carries no field 7 (terrain list); there is no terrain table to append to')
    if len(found) > 1:
        raise CreateError(f'level carries {len(found)} field 7 entries; expected exactly one')
    return found[0]


def terrain_entries(blob: bytes) -> list[g.Field]:
    return [c for c in g.parse_fields(field7_of(blob).data or b'') if c.number == TERRAIN_FIELD_ID and c.wire_type == g.WIRE_LENGTH]


def entry_parts(entry: g.Field) -> list[g.Field]:
    return g.parse_fields(entry.data or b'')


def entry_id(parts: list[g.Field]) -> int | None:
    field = next((f for f in parts if f.number == TERRAIN_FIELD_ID and f.wire_type == g.WIRE_VARINT), None)
    return None if field is None else field.value


def entry_transform(parts: list[g.Field]) -> g.Field | None:
    return next((f for f in parts if f.number == TERRAIN_FIELD_TRANSFORM and f.wire_type == g.WIRE_LENGTH), None)


def cell_coord(field: g.Field) -> int:
    parts = g.parse_fields(field.data or b'')
    coord = next((f.value for f in parts if f.number == CELL_FIELD_COORD and f.wire_type == g.WIRE_VARINT), None)
    if coord is None:
        raise CreateError('terrain cell has no field 1 coordinate')
    return coord


def resolve_terrain_id(terrain_id: int | None, existing_ids: list[int], blob: bytes) -> int:
    if terrain_id is None:
        raise CreateError('必须指定未占用的地形编号')
    if isinstance(terrain_id, bool) or not isinstance(terrain_id, int) or terrain_id <= 0:
        raise CreateError(f'terrain id must be a positive int, got {terrain_id!r}')
    if terrain_id in existing_ids:
        raise CreateError(f"terrain id {terrain_id} is already used by this level's terrain list {existing_ids}")
    needle = _varint_bytes(terrain_id)
    if needle in blob:
        raise CreateError(f"terrain id {terrain_id} already appears in this level's bytes (varint {needle.hex()}); pick a free id")
    return terrain_id


def default_grid_coords() -> set[int]:
    return {x | z << 16 for x in range(GRID_MIN, GRID_MAX + 1) for z in range(GRID_MIN, GRID_MAX + 1)}


def _fix_appended_entry(level_fields: list[g.Field], source_transform: g.Field) -> None:
    index = next((i for i, f in enumerate(level_fields) if f.number == FIELD_TERRAIN_LIST and f.wire_type == g.WIRE_LENGTH))
    children = g.parse_fields(level_fields[index].data or b'')
    if not children or children[-1].number != TERRAIN_FIELD_ID or children[-1].wire_type != g.WIRE_LENGTH:
        raise CreateError('add_terrain did not append a terrain entry at the end of field 7')
    parts = entry_parts(children[-1])
    meta: list[g.Field] = []
    cells: list[g.Field] = []
    for field in parts:
        if field.number == TERRAIN_FIELD_CELL and field.wire_type == g.WIRE_LENGTH:
            cells.append(field)
        elif field.number == TERRAIN_FIELD_TRANSFORM and field.wire_type == g.WIRE_LENGTH:
            meta.append(g.Field(TERRAIN_FIELD_TRANSFORM, g.WIRE_LENGTH, data=source_transform.data))
        else:
            meta.append(field)
    cells.sort(key=lambda f: (cell_coord(f) & 65535, cell_coord(f) >> 16))
    children[-1] = g.Field(TERRAIN_FIELD_ID, g.WIRE_LENGTH, data=g.encode_fields(meta + cells))
    level_fields[index] = g.Field(FIELD_TERRAIN_LIST, g.WIRE_LENGTH, data=g.encode_fields(children))


def plan_create(blob: bytes, *, terrain_id: int | None=None, name: str=DEFAULT_NAME) -> tuple[bytes, dict]:
    if not isinstance(blob, bytes):
        raise CreateError(f'plan_create takes bytes, got {type(blob).__name__}')
    if not isinstance(name, str) or not name.strip():
        raise CreateError(f'name must be a non-empty string, got {name!r}')
    before = th.blob_snapshot(blob)
    entries = terrain_entries(blob)
    if not entries:
        raise CreateError('field 7 holds no terrain entry; this primitive appends after an existing terrain')
    existing_ids = [entry_id(entry_parts(e)) for e in entries]
    if any((i is None for i in existing_ids)):
        raise CreateError(f'existing terrain entry carries no field 1 id: {existing_ids}')
    source_parts = entry_parts(entries[0])
    source_transform = entry_transform(source_parts)
    if source_transform is None or source_transform.data is None:
        raise CreateError('the existing terrain carries no field 3 transform; refusing to invent one')
    transform_xyz = terrain._decode_transform(source_transform)
    if transform_xyz is None:
        raise CreateError("the existing terrain's field 3 does not decode to three float32s")
    new_id = resolve_terrain_id(terrain_id, existing_ids, blob)
    roots = g.parse_fields(g.decode_container(blob).payload)
    level = terrain.Level(level_id=0, name='', raw=roots)
    terrain.add_terrain(level.raw, terrain_id=new_id, name=name, transform=transform_xyz, cells=terrain.default_cells())
    _fix_appended_entry(level.raw, source_transform)
    new_blob = terrain.to_level_bytes(level)
    after = th.blob_snapshot(new_blob)
    before_f7 = field7_of(blob)
    after_f7 = field7_of(new_blob)
    after_entries = terrain_entries(new_blob)
    if len(after_entries) != len(entries) + 1:
        raise CreateError(f'terrain count did not grow by one: {len(entries)} -> {len(after_entries)}')
    added_entry = g.encode_fields([after_entries[-1]])
    problems: list[str] = []
    if after.header != before.header:
        problems.append(f'container header changed {before.header} -> {after.header}')
    if after.non_terrain_root != before.non_terrain_root:
        problems.append('root fields other than field 7 changed')
    if len(after.terrains) != len(before.terrains) + 1:
        problems.append(f'terrain count changed {len(before.terrains)} -> {len(after.terrains)}')
    for index, (before_meta, before_cells) in enumerate(before.terrains):
        after_meta, after_cells = after.terrains[index]
        if before_meta != after_meta:
            problems.append(f'terrain {index}: non-cell fields changed')
        if before_cells != after_cells:
            changed = [hex(c) for c in before_cells if before_cells.get(c) != after_cells.get(c)]
            problems.append(f'terrain {index}: existing terrain cells changed {changed[:8]} / added {[hex(c) for c in sorted(set(after_cells) - set(before_cells))][:8]}')
    if not (after_f7.data or b'').startswith(before_f7.data or b''):
        problems.append('field 7 payload is not the original payload plus the new entry')
    if len(after_f7.data or b'') != len(before_f7.data or b'') + len(added_entry):
        problems.append(f"field 7 grew {len(after_f7.data or b'') - len(before_f7.data or b'')} B, the new entry is {len(added_entry)} B")
    new_meta, new_cells = after.terrains[-1]
    if set(new_cells) != default_grid_coords():
        missing = sorted(default_grid_coords() - set(new_cells))[:8]
        extra = sorted(set(new_cells) - default_grid_coords())[:8]
        problems.append(f'new terrain grid is not the default 20x20 x/z {GRID_MIN}..{GRID_MAX} (missing {[hex(c) for c in missing]}, extra {[hex(c) for c in extra]})')
    if len(new_cells) != CELLS_PER_TERRAIN:
        problems.append(f'new terrain has {len(new_cells)} cells, expected {CELLS_PER_TERRAIN}')
    wrong_values = {c: th.cell_height(v) for c, v in new_cells.items() if th.cell_height(v) != DEFAULT_CELL_VALUE}
    if wrong_values:
        problems.append(f'new terrain cells not at default layer {DEFAULT_CELL_VALUE}: {[(hex(c), v) for c, v in list(wrong_values.items())[:8]]}')
    new_parts = entry_parts(after_entries[-1])
    if entry_id(new_parts) != new_id:
        problems.append(f'new terrain id {entry_id(new_parts)} != requested {new_id}')
    new_transform = entry_transform(new_parts)
    if new_transform is None or new_transform.data != source_transform.data:
        problems.append("new terrain transform bytes differ from the existing terrain's")
    if problems:
        raise CreateError('post-append in-memory self-check failed: ' + '; '.join(problems))
    digests_before = terrain.terrain_digests(blob)
    digests_after = terrain.terrain_digests(new_blob)
    if digests_after[:len(digests_before)] != digests_before:
        raise CreateError('per-terrain sha256 of an existing terrain changed')
    return (new_blob, {'terrainId': new_id, 'name': name, 'terrainCountBefore': len(entries), 'terrainCountAfter': len(after_entries), 'newTerrainIndex': len(after_entries) - 1, 'existingTerrainIds': existing_ids, 'cellsAdded': CELLS_PER_TERRAIN, 'layer': DEFAULT_CELL_VALUE, 'grid': {'x': [GRID_MIN, GRID_MAX], 'z': [GRID_MIN, GRID_MAX], 'side': GRID_SIDE}, 'transformRawHex': (source_transform.data or b'').hex(), 'transform': list(transform_xyz), 'entryBytes': len(added_entry), 'field7LenBefore': len(before_f7.data or b''), 'field7LenAfter': len(after_f7.data or b''), 'existingTerrainsByteIdentical': True, 'existingTerrainDigests': digests_before, 'nonTerrainFieldsByteIdentical': True, 'sizeBefore': len(blob), 'sizeAfter': len(new_blob), 'sizeDelta': len(new_blob) - len(blob)})
