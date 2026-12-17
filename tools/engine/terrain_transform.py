from __future__ import annotations
import struct
import gil_container as g
import terrain


class TransformError(RuntimeError):
    pass


def float32(value: float) -> float:
    return struct.unpack('<f', struct.pack('<f', value))[0]


def float32_bits(value: float) -> int:
    return struct.unpack('<I', struct.pack('<f', float32(value)))[0]


def container_roots(blob: bytes) -> tuple[g.Container, list[g.Field], int]:
    container = g.decode_container(blob)
    roots = g.parse_fields(container.payload)
    positions = [i for i, f in enumerate(roots) if f.number == 7 and f.wire_type == g.WIRE_LENGTH]
    if len(positions) != 1:
        raise TransformError(f'level carries {len(positions)} terrain lists, expected 1')
    return (container, roots, positions[0])


def entry_parts(roots: list[g.Field], field7_pos: int, terrain_index: int) -> tuple[g.Field, list[g.Field], int]:
    field7 = roots[field7_pos]
    children = g.parse_fields(field7.data or b'')
    entries = [i for i, f in enumerate(children) if f.number == 1 and f.wire_type == g.WIRE_LENGTH]
    if terrain_index < 0 or terrain_index >= len(entries):
        raise TransformError(f'terrain-index {terrain_index} out of range: level has {len(entries)} terrain entries')
    position = entries[terrain_index]
    return (children[position], children, position)


def split_entry(entry: g.Field) -> tuple[list[g.Field], int]:
    parts = g.parse_fields(entry.data or b'')
    positions = [i for i, f in enumerate(parts) if f.number == 3 and f.wire_type == g.WIRE_LENGTH]
    if len(positions) != 1:
        raise TransformError(f'terrain entry carries {len(positions)} transform fields, expected 1')
    return (parts, positions[0])


def decode_xyz(field: g.Field) -> tuple[tuple[float, float, float], str]:
    inner = g.parse_fields(field.data or b'')
    holders = [f for f in inner if f.number == 1 and f.wire_type == g.WIRE_LENGTH]
    if len(holders) != 1 or not holders[0].data:
        raise TransformError('transform field has no single XYZ holder')
    coords = [f for f in g.parse_fields(holders[0].data) if f.wire_type == g.WIRE_32BIT]
    if len(coords) != 3:
        raise TransformError(f'transform holder carries {len(coords)} float32 values, expected 3')
    ordered = sorted(coords, key=lambda f: f.number)
    values = tuple((struct.unpack('<f', f.value.to_bytes(4, 'little'))[0] for f in ordered))
    return (values, g.encode_fields([field]).hex())


def rebuild_transform(field: g.Field, xyz: tuple[float, float, float]) -> g.Field:
    inner = g.parse_fields(field.data or b'')
    holder_index = next((i for i, child in enumerate(inner) if child.number == 1 and child.wire_type == g.WIRE_LENGTH), None)
    if holder_index is None:
        raise TransformError('transform field has no XYZ holder')
    coords = sorted((f for f in g.parse_fields(inner[holder_index].data or b'') if f.wire_type == g.WIRE_32BIT), key=lambda f: f.number)
    if len(coords) != 3:
        raise TransformError('transform holder does not carry three float32 values')
    holder = g.encode_fields([g.Field(f.number, g.WIRE_32BIT, value=float32_bits(value)) for f, value in zip(coords, xyz)])
    rebuilt = list(inner)
    rebuilt[holder_index] = g.Field(1, g.WIRE_LENGTH, data=holder)
    return g.Field(3, g.WIRE_LENGTH, data=g.encode_fields(rebuilt))


def entry_signature(entry: g.Field) -> tuple[dict[int, bytes], list[bytes]]:
    parts = g.parse_fields(entry.data or b'')
    per_number: dict[int, list[bytes]] = {}
    cells: list[bytes] = []
    for field in parts:
        encoded = g.encode_fields([field])
        per_number.setdefault(field.number, []).append(encoded)
        if field.number == terrain.TERRAIN_FIELD_CELL:
            cells.append(encoded)
    return ({number: b''.join(chunks) for number, chunks in per_number.items()}, cells)
