from __future__ import annotations
import struct
from dataclasses import dataclass, field
import gil_container as gc
NODEGRAPH_FIELD = 10
ENTRY_FIELD = 1
ENTRY_RECORD_FIELD = 1
RECORD_HEADER_FIELD = 1
RECORD_NAME_FIELD = 2
RECORD_NODE_FIELD = 3
TABLE_FOOTER_FIELD = 3
TABLE_TRAILER_FIELD = 7
HEADER_GRAPH_ID_FIELD = 5
NODE_INDEX_FIELD = 1
NODE_KIND_FIELD = 2
NODE_KIND_MIRROR_FIELD = 3
NODE_PORT_FIELD = 4
NODE_X_FIELD = 5
NODE_Y_FIELD = 6
KIND_CATEGORY_FIELDS = (1, 2, 3)
KIND_DEFINITION_FIELD = 5


class NodeGraphError(ValueError):
    pass


def _first(fields: list[gc.Field], number: int) -> gc.Field | None:
    for f in fields:
        if f.number == number:
            return f
    return None


def _all(fields: list[gc.Field], number: int) -> list[gc.Field]:
    return [f for f in fields if f.number == number]


def _varint_value(f: gc.Field | None) -> int | None:
    return f.value if f is not None and f.wire_type == gc.WIRE_VARINT else None


def _float32(f: gc.Field | None) -> float | None:
    if f is None or f.wire_type != gc.WIRE_32BIT or f.value is None:
        return None
    return struct.unpack('<f', struct.pack('<I', f.value & 4294967295))[0]


def _decode_text(f: gc.Field | None) -> str | None:
    if f is None or f.wire_type != gc.WIRE_LENGTH or f.data is None:
        return None
    return f.data.decode('utf-8', 'replace')


def _rebuild(container: gc.Container, payload: bytes) -> bytes:
    return gc.encode_container(gc.Container(subtype=container.subtype, payload=payload, version=container.version, magic=container.magic, trailer=container.trailer))


def _level_container(blob: bytes, source: str='<bytes>') -> gc.Container:
    container = gc.decode_container(blob)
    if container.subtype != gc.SUBTYPE_LEVEL:
        raise NodeGraphError(f'{source} is container subtype {container.subtype}, not a level (2)')
    return container


def _table_index(top: list[gc.Field]) -> int:
    indices = [i for i, f in enumerate(top) if f.number == NODEGRAPH_FIELD and f.wire_type == gc.WIRE_LENGTH]
    if len(indices) != 1:
        raise NodeGraphError(f'root field {NODEGRAPH_FIELD} occurs {len(indices)} times; need exactly 1')
    return indices[0]


@dataclass
class GraphNode:
    index: int | None
    definition_id: int | None
    category: tuple[int, ...]
    x: float | None
    y: float | None
    port_count: int
    kind_record_identical: bool
    second_kind_id: int | None
    fields: list[gc.Field] = field(default_factory=list)


@dataclass
class GraphRecord:
    graph_id: int
    name: str | None
    header: dict[int, int]
    nodes: list[GraphNode] = field(default_factory=list)
    raw: list[gc.Field] = field(default_factory=list)

    @property
    def node_count(self) -> int:
        return len(self.nodes)


@dataclass
class GraphTable:
    field_bytes: int
    records: list[GraphRecord]
    footer: dict | None
    trailer: int | None
    raw: list[gc.Field] = field(default_factory=list)

    @property
    def node_count(self) -> int:
        return sum((r.node_count for r in self.records))

    @property
    def graph_ids(self) -> list[int]:
        return [r.graph_id for r in self.records]


def parse_node(raw: gc.Field) -> GraphNode:
    kids = gc.parse_fields(raw.data or b'')
    kind_field = _first(kids, NODE_KIND_FIELD)
    kind_kids = gc.parse_fields(kind_field.data or b'') if kind_field is not None and kind_field.wire_type == gc.WIRE_LENGTH else []
    category = tuple((value for value in (_varint_value(_first(kind_kids, n)) for n in KIND_CATEGORY_FIELDS) if value is not None))
    mirror = _first(kids, NODE_KIND_MIRROR_FIELD)
    mirror_kids = gc.parse_fields(mirror.data or b'') if mirror is not None and mirror.wire_type == gc.WIRE_LENGTH else []
    return GraphNode(index=_varint_value(_first(kids, NODE_INDEX_FIELD)), definition_id=_varint_value(_first(kind_kids, KIND_DEFINITION_FIELD)), category=category, x=_float32(_first(kids, NODE_X_FIELD)), y=_float32(_first(kids, NODE_Y_FIELD)), port_count=len([f for f in _all(kids, NODE_PORT_FIELD) if f.wire_type == gc.WIRE_LENGTH]), kind_record_identical=mirror is not None and mirror.wire_type == gc.WIRE_LENGTH and (kind_field is not None) and (mirror.data == kind_field.data), second_kind_id=_varint_value(_first(mirror_kids, KIND_DEFINITION_FIELD)), fields=kids)


def _parse_record(entry: gc.Field, warnings: list[str]) -> GraphRecord | None:
    entry_fields = gc.parse_fields(entry.data or b'')
    wrappers = [f for f in entry_fields if f.number == ENTRY_RECORD_FIELD and f.wire_type == gc.WIRE_LENGTH]
    if not wrappers:
        warnings.append('a field 10 entry has no field 1 wrapper; skipped')
        return None
    if len(wrappers) > 1:
        warnings.append(f'a field 10 entry has {len(wrappers)} field 1 wrappers; using the first')
    record = gc.parse_fields(wrappers[0].data or b'')
    header_field = _first(record, RECORD_HEADER_FIELD)
    header: dict[int, int] = {}
    if header_field is not None and header_field.wire_type == gc.WIRE_LENGTH:
        for child in gc.parse_fields(header_field.data or b''):
            if child.wire_type == gc.WIRE_VARINT:
                header[child.number] = child.value or 0
    graph_id = header.get(HEADER_GRAPH_ID_FIELD)
    if graph_id is None:
        warnings.append('a graph record has no header field 5 (graph id); skipped')
        return None
    nodes = [parse_node(f) for f in _all(record, RECORD_NODE_FIELD) if f.wire_type == gc.WIRE_LENGTH]
    return GraphRecord(graph_id=graph_id, name=_decode_text(_first(record, RECORD_NAME_FIELD)), header=header, nodes=nodes, raw=record)


def parse_graph_table(top: list[gc.Field], source: str='<bytes>') -> GraphTable:
    index = _table_index(top)
    table = top[index]
    raw = table.data or b''
    children = gc.parse_fields(raw)
    warnings: list[str] = []
    records: list[GraphRecord] = []
    for child in children:
        if child.number == ENTRY_FIELD and child.wire_type == gc.WIRE_LENGTH:
            record = _parse_record(child, warnings)
            if record is not None:
                records.append(record)
    footer = None
    footer_field = _first(children, TABLE_FOOTER_FIELD)
    if footer_field is not None and footer_field.wire_type == gc.WIRE_LENGTH:
        footer_fields = gc.parse_fields(footer_field.data or b'')
        footer = {'bytes': footer_field.data.hex(), 'fields': []}
        for f in footer_fields:
            if f.wire_type == gc.WIRE_VARINT:
                footer['fields'].append({'number': f.number, 'value': f.value})
            elif f.wire_type == gc.WIRE_LENGTH:
                inner = None
                try:
                    inner = gc.parse_fields(f.data or b'')
                except gc.ContainerError:
                    pass
                footer['fields'].append({'number': f.number, 'bytes': (f.data or b'').hex(), 'texts': [x.data.decode('utf-8', 'replace') for x in inner or [] if x.wire_type == gc.WIRE_LENGTH]})
    trailer = _varint_value(_first(children, TABLE_TRAILER_FIELD))
    table_obj = GraphTable(field_bytes=len(raw), records=records, footer=footer, trailer=trailer, raw=children)
    if warnings:
        setattr(table_obj, 'warnings', warnings)
    return table_obj


def read_level_table(blob: bytes, source: str='<bytes>') -> tuple[GraphTable, bytes, bool]:
    container = _level_container(blob, source)
    payload = container.payload
    top = gc.parse_fields(payload)
    if not any((f.number == NODEGRAPH_FIELD and f.wire_type == gc.WIRE_LENGTH for f in top)):
        return (GraphTable(field_bytes=0, records=[], footer=None, trailer=None), payload, True)
    table = parse_graph_table(top, source)
    round_trip = gc.encode_fields(top) == payload and gc.encode_container(container) == blob
    return (table, payload, round_trip)
