from __future__ import annotations
import struct
from dataclasses import dataclass
import gil_container as gc
import nodegraph_edit as ng
PIN_SELF_FIELD = 1
PIN_DECL_FIELD = 3
PIN_CONNECTION_FIELD = 5
SIGNATURE_KIND_FIELD = 1
SIGNATURE_INDEX_FIELD = 2
CONNECTION_NODE_FIELD = 1
CONNECTION_TARGET_FIELD = 2
CONNECTION_MIRROR_FIELD = 3
PIN_KIND_EXEC_OUT = 2
PIN_KIND_EXEC_IN = 1
PIN_KIND_DATA_OUT = 4
PIN_KIND_DATA_IN = 3
GRAPH_FORM_A_VALUE_FIELDS = (101, 102, 104, 105, 106)
SERVER_TYPE_SLOTS = {3: 'int', 4: 'bool', 5: 'float', 6: 'string', 13: 'enum', 14: 'enum', 18: 'enum', 20: 'config-id'}


@dataclass
class GraphEdge:
    source_node: int | None
    source_kind: int | None
    source_index: int
    target_node: int | None
    target_kind: int | None
    target_index: int
    direction: str
    signature_mirrored: bool


@dataclass
class GraphValue:
    node: int | None
    port_kind: int | None
    port_index: int
    form: str
    server_param_type: int | None
    storage: int | None
    value_field: int | None
    value: int | float | str | None
    value_kind: str | None
    explicit: bool
    choice_index: int | None


def _first(fields: list[gc.Field], number: int) -> gc.Field | None:
    return next((f for f in fields if f.number == number), None)


def _all(fields: list[gc.Field], number: int) -> list[gc.Field]:
    return [f for f in fields if f.number == number]


def _varint(f: gc.Field | None) -> int | None:
    return f.value if f is not None and f.wire_type == gc.WIRE_VARINT else None


def _message(f: gc.Field | None) -> list[gc.Field] | None:
    if f is None or f.wire_type != gc.WIRE_LENGTH:
        return None
    return gc.parse_fields(f.data or b'')


def _signature(fields: list[gc.Field]) -> tuple[int | None, int]:
    return (_varint(_first(fields, SIGNATURE_KIND_FIELD)), _varint(_first(fields, SIGNATURE_INDEX_FIELD)) or 0)


def _node_children(node: ng.GraphNode | gc.Field) -> tuple[list[gc.Field], int | None]:
    if isinstance(node, ng.GraphNode):
        return (node.fields, node.index)
    return (_message(node) or [], None)


def _float32(f: gc.Field | None) -> float | None:
    if f is None or f.wire_type != gc.WIRE_32BIT or f.value is None:
        return None
    return struct.unpack('<f', struct.pack('<I', f.value & 4294967295))[0]


def parse_connections(node: ng.GraphNode | gc.Field) -> list[GraphEdge]:
    kids, source_node = _node_children(node)
    edges: list[GraphEdge] = []
    for pin in _all(kids, ng.NODE_PORT_FIELD):
        if pin.wire_type != gc.WIRE_LENGTH:
            continue
        pin_kids = gc.parse_fields(pin.data or b'')
        self_kind, self_index = _signature(_message(_first(pin_kids, PIN_SELF_FIELD)) or [])
        for connection in _all(pin_kids, PIN_CONNECTION_FIELD):
            if connection.wire_type != gc.WIRE_LENGTH:
                continue
            connection_kids = gc.parse_fields(connection.data or b'')
            target_field = _first(connection_kids, CONNECTION_TARGET_FIELD)
            other_node = _varint(_first(connection_kids, CONNECTION_NODE_FIELD))
            other_kind, other_index = _signature(_message(target_field) or [])
            mirror_field = _first(connection_kids, CONNECTION_MIRROR_FIELD)
            mirrored = target_field is not None and mirror_field is not None and (mirror_field.wire_type == gc.WIRE_LENGTH) and (mirror_field.data == target_field.data)
            if (self_kind, other_kind) == (PIN_KIND_EXEC_OUT, PIN_KIND_EXEC_IN):
                direction = 'execution'
                source = (source_node, self_kind, self_index)
                target = (other_node, other_kind, other_index)
            elif (self_kind, other_kind) == (PIN_KIND_DATA_IN, PIN_KIND_DATA_OUT):
                direction = 'data'
                source = (other_node, other_kind, other_index)
                target = (source_node, self_kind, self_index)
            else:
                direction = 'unknown'
                source = (source_node, self_kind, self_index)
                target = (other_node, other_kind, other_index)
            edges.append(GraphEdge(*source, *target, direction, mirrored))
    return edges


def _slot_server_type(type_fields: list[gc.Field]) -> int | None:
    slot = _message(_first(type_fields, 4)) or []
    variant = _varint(_first(slot, 1))
    if variant == 2:
        sub = _message(_first(slot, 101)) or []
        return _varint(_first(sub, 2))
    sub = _message(_first(slot, 100)) or []
    return _varint(_first(sub, 1))


def _holder_value(holder: gc.Field) -> int | float | str:
    inner = _message(holder) or []
    raw = _first(inner, 1)
    if holder.number == 105:
        return (raw.data or b'').decode('utf-8', 'replace') if raw is not None else ''
    if holder.number == 104:
        value = _float32(raw)
        return value if value is not None else 0.0
    return raw.value if raw is not None else 0


def _value_kind(server_type: int | None, value_field: int | None) -> str | None:
    if server_type in SERVER_TYPE_SLOTS:
        return SERVER_TYPE_SLOTS[server_type]
    return {101: 'config-id', 102: 'int', 104: 'float', 105: 'string', 106: 'int'}.get(value_field)


def _parse_pin_value(pin3: list[gc.Field], node: int | None, port_kind: int, port_index: int) -> GraphValue | None:
    f110 = _message(_first(pin3, 110))
    if f110 is not None:
        type_record = _message(_first(f110, 2))
        if type_record is None:
            return None
        holder = next((f for f in type_record if f.number in GRAPH_FORM_A_VALUE_FIELDS), None)
        if holder is None:
            return None
        server_type = _slot_server_type(type_record)
        return GraphValue(node=node, port_kind=port_kind, port_index=port_index, form='A', server_param_type=server_type, storage=_varint(_first(type_record, 1)), value_field=holder.number, value=_holder_value(holder), value_kind=_value_kind(server_type, holder.number), explicit=_varint(_first(type_record, 2)) == 1, choice_index=_varint(_first(f110, 1)) or 0)
    holder = next((f for f in pin3 if f.number in GRAPH_FORM_A_VALUE_FIELDS), None)
    if holder is None or _message(_first(pin3, 4)) is None:
        return None
    server_type = _slot_server_type(pin3)
    return GraphValue(node=node, port_kind=port_kind, port_index=port_index, form='B', server_param_type=server_type, storage=_varint(_first(pin3, 1)), value_field=holder.number, value=_holder_value(holder), value_kind=_value_kind(server_type, holder.number), explicit=True, choice_index=None)


def parse_values(node: ng.GraphNode | gc.Field) -> list[GraphValue]:
    kids, node_index = _node_children(node)
    values: list[GraphValue] = []
    for pin in _all(kids, ng.NODE_PORT_FIELD):
        if pin.wire_type != gc.WIRE_LENGTH:
            continue
        pin_kids = gc.parse_fields(pin.data or b'')
        kind, index = _signature(_message(_first(pin_kids, PIN_SELF_FIELD)) or [])
        if kind != PIN_KIND_DATA_IN:
            continue
        if _all(pin_kids, PIN_CONNECTION_FIELD):
            continue
        pin3 = _first(pin_kids, PIN_DECL_FIELD)
        if pin3 is None or pin3.wire_type != gc.WIRE_LENGTH:
            continue
        value = _parse_pin_value(gc.parse_fields(pin3.data or b''), node_index, kind, index)
        if value is not None:
            values.append(value)
    return values
