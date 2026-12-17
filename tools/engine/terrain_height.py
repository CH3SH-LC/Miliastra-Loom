from __future__ import annotations
from dataclasses import dataclass
import gil_container as g
import terrain
CELL_FIELD = terrain.TERRAIN_FIELD_CELL


class HeightError(terrain.TerrainError):
    pass


@dataclass(frozen=True)
class TerrainSnapshot:
    header: tuple[int, int, int, int]
    payload_len: int
    non_terrain_root: bytes
    terrains: tuple[tuple[bytes, dict[int, bytes]], ...]


def blob_snapshot(blob: bytes) -> TerrainSnapshot:
    container = g.decode_container(blob)
    roots = g.parse_fields(container.payload)
    field7s = [f for f in roots if f.number == terrain.FIELD_TERRAIN_LIST]
    if not field7s:
        raise HeightError('level carries no field 7 (terrain list)')
    f7 = field7s[0]
    if f7.wire_type != g.WIRE_LENGTH:
        raise HeightError(f'field 7 is wire type {f7.wire_type}, expected length-delimited')
    non7 = g.encode_fields([f for f in roots if f.number != terrain.FIELD_TERRAIN_LIST])
    terrains: list[tuple[bytes, dict[int, bytes]]] = []
    for entry in g.parse_fields(f7.data or b''):
        if entry.number != terrain.TERRAIN_FIELD_ID or entry.wire_type != g.WIRE_LENGTH:
            continue
        parts = g.parse_fields(entry.data or b'')
        meta = g.encode_fields([f for f in parts if f.number != CELL_FIELD])
        cells: dict[int, bytes] = {}
        for cell in parts:
            if cell.number != CELL_FIELD or cell.wire_type != g.WIRE_LENGTH:
                continue
            cell_parts = g.parse_fields(cell.data or b'')
            coord_field = next((f for f in cell_parts if f.number == terrain.CELL_FIELD_COORD), None)
            if coord_field is None or coord_field.value is None:
                raise HeightError('terrain cell has no field 1 coordinate')
            coord = coord_field.value
            if coord in cells:
                raise HeightError(f'terrain has duplicate cell coordinate {coord:#x}')
            cells[coord] = g.encode_fields(cell_parts)
        terrains.append((meta, cells))
    return TerrainSnapshot(header=(container.version, container.magic, container.subtype, container.trailer), payload_len=len(container.payload), non_terrain_root=non7, terrains=tuple(terrains))


def cell_height(cell_bytes: bytes) -> int | None:
    parts = g.parse_fields(cell_bytes)
    value = next((f for f in parts if f.number == terrain.CELL_FIELD_VALUE), None)
    return None if value is None else value.value
