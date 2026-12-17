from __future__ import annotations
import gil_container as gc
import nodegraph_edit as ne
ENTITY_TABLE_FIELD = 5
ENTRY_ID_FIELD = 1
COMPONENT_FIELD = 6
WRAPPER_KIND_FIELD = 1
KIND3 = 3
KIND3_PAYLOAD_FIELD = 13
ELEMENT_FIELD = 1
ELEMENT_BODY_FIELD = 1
BODY_FLAG_FIELD = 1
BODY_FLAG_VALUE = 1
BODY_GRAPH_FIELD = 2
BODY_CLASS_FIELD = 501
BODY_CLASS_VALUE = 20000
ELEMENT_BYTES = 17
GRAPH_VARINT_MIN = 1 << 28
GRAPH_VARINT_MAX = 1 << 35


class GraphMountError(ValueError):
    pass


class Refusal(GraphMountError):
    pass


def _level(blob: bytes) -> tuple[gc.Container, list[gc.Field]]:
    container = gc.decode_container(blob)
    if container.subtype != gc.SUBTYPE_LEVEL:
        raise GraphMountError(f'container subtype {container.subtype} is not a level (2)')
    return (container, gc.parse_fields(container.payload))


def _encode(container: gc.Container, top: list[gc.Field]) -> bytes:
    return gc.encode_container(gc.Container(subtype=container.subtype, payload=gc.encode_fields(top), version=container.version, magic=container.magic, trailer=container.trailer))


def _locate(top: list[gc.Field], entity_id: int):
    hits = []
    for table_index, field in enumerate(top):
        if field.number != ENTITY_TABLE_FIELD or field.wire_type != gc.WIRE_LENGTH:
            continue
        entries = gc.parse_fields(field.data or b'')
        for entry_index, entry in enumerate(entries):
            if entry.wire_type != gc.WIRE_LENGTH:
                continue
            body = gc.parse_fields(entry.data or b'')
            id_field = next((f for f in body if f.number == ENTRY_ID_FIELD and f.wire_type == gc.WIRE_VARINT), None)
            if id_field is not None and id_field.value == entity_id:
                hits.append((table_index, entry_index, entries, body, entry))
    if not hits:
        raise Refusal(f'entity {entity_id} is not present in root field 5')
    if len(hits) > 1:
        raise Refusal(f'entity {entity_id} appears {len(hits)} times; refusing to guess')
    return hits[0]


def _entity_ids(top: list[gc.Field]) -> list[int]:
    ids: list[int] = []
    for field in top:
        if field.number != ENTITY_TABLE_FIELD or field.wire_type != gc.WIRE_LENGTH:
            continue
        for entry in gc.parse_fields(field.data or b''):
            if entry.wire_type != gc.WIRE_LENGTH:
                continue
            body = gc.parse_fields(entry.data or b'')
            id_field = next((f for f in body if f.number == ENTRY_ID_FIELD and f.wire_type == gc.WIRE_VARINT), None)
            if id_field is not None:
                ids.append(id_field.value or 0)
    return ids


def _kind3_wrappers(body: list[gc.Field]) -> list[tuple[gc.Field, list[gc.Field]]]:
    out = []
    for field in body:
        if field.number != COMPONENT_FIELD or field.wire_type != gc.WIRE_LENGTH:
            continue
        kids = gc.parse_fields(field.data or b'')
        kind = next((f for f in kids if f.number == WRAPPER_KIND_FIELD and f.wire_type == gc.WIRE_VARINT), None)
        if kind is not None and kind.value == KIND3:
            out.append((field, kids))
    return out


def _kind3_required(body: list[gc.Field]):
    matches = _kind3_wrappers(body)
    if not matches:
        raise Refusal('entity has no 6/kind3 component; this primitive does not create one')
    if len(matches) > 1:
        raise Refusal(f'entity has {len(matches)} 6/kind3 wrappers; refusing to guess')
    return matches[0]


def _payload_field(kids: list[gc.Field]):
    matches = [f for f in kids if f.number == KIND3_PAYLOAD_FIELD]
    if not matches:
        return None
    if len(matches) > 1:
        raise Refusal(f'kind3 wrapper has {len(matches)} field-13 payloads')
    field = matches[0]
    if field.wire_type != gc.WIRE_LENGTH:
        raise GraphMountError('kind3 field 13 is not length-delimited')
    return field


def _element_graph_id(field: gc.Field) -> int:
    if field.number != ELEMENT_FIELD or field.wire_type != gc.WIRE_LENGTH:
        raise GraphMountError(f'payload13 child is not a length-delimited field 1: {field.number}')
    inner = gc.parse_fields(field.data or b'')
    if len(inner) != 1 or inner[0].number != ELEMENT_BODY_FIELD or inner[0].wire_type != gc.WIRE_LENGTH:
        raise GraphMountError('element does not wrap exactly one field-1 body')
    body = gc.parse_fields(inner[0].data or b'')
    graph = [f for f in body if f.number == BODY_GRAPH_FIELD and f.wire_type == gc.WIRE_VARINT]
    if len(graph) != 1:
        raise GraphMountError('element body has no single field-2 graph id')
    return graph[0].value or 0


def _elements(kids: list[gc.Field]) -> tuple[gc.Field | None, list[gc.Field]]:
    payload = _payload_field(kids)
    if payload is None:
        return (None, [])
    elements = gc.parse_fields(payload.data or b'')
    for element in elements:
        _element_graph_id(element)
    return (payload, elements)


def _mounted(kids: list[gc.Field]) -> list[int]:
    _payload, elements = _elements(kids)
    return [_element_graph_id(e) for e in elements]


def _graph_ids(top: list[gc.Field]) -> list[int]:
    try:
        return ne.parse_graph_table(top).graph_ids
    except ne.NodeGraphError as exc:
        raise Refusal(f'cannot validate graph id against root field 10: {exc}') from exc


def _build_element(graph_id: int) -> bytes:
    if not GRAPH_VARINT_MIN <= graph_id < GRAPH_VARINT_MAX:
        raise Refusal(f'graph id {graph_id} is outside the 5-byte varint range [{GRAPH_VARINT_MIN}, {GRAPH_VARINT_MAX}); element width unverified')
    body = gc.encode_fields([gc.Field(BODY_FLAG_FIELD, gc.WIRE_VARINT, value=BODY_FLAG_VALUE), gc.Field(BODY_GRAPH_FIELD, gc.WIRE_VARINT, value=graph_id), gc.Field(BODY_CLASS_FIELD, gc.WIRE_VARINT, value=BODY_CLASS_VALUE)])
    inner = gc.encode_fields([gc.Field(ELEMENT_BODY_FIELD, gc.WIRE_LENGTH, data=body)])
    element = gc.encode_fields([gc.Field(ELEMENT_FIELD, gc.WIRE_LENGTH, data=inner)])
    if len(element) != ELEMENT_BYTES:
        raise GraphMountError(f'built element is {len(element)} B, expected {ELEMENT_BYTES}')
    return element


def _commit(container: gc.Container, top: list[gc.Field], table_index: int, entry_index: int, entries: list[gc.Field], new_body: list[gc.Field], entity_id: int) -> bytes:
    entry = entries[entry_index]
    entries[entry_index] = gc.Field(entry.number, gc.WIRE_LENGTH, data=gc.encode_fields(new_body))
    table = top[table_index]
    top[table_index] = gc.Field(table.number, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return _encode(container, top)


def mount(blob: bytes, entity_id: int, graph_id: int) -> tuple[bytes, dict]:
    container, top = _level(blob)
    table_index, entry_index, entries, body, _entry = _locate(top, entity_id)
    wrapper, kids = _kind3_required(body)
    payload = _payload_field(kids)
    if payload is None:
        raise Refusal(f'entity {entity_id} 6/kind3 has no field-13 payload')
    graph_ids = _graph_ids(top)
    if graph_id not in graph_ids:
        raise Refusal(f'graph id {graph_id} is not a record in root field 10 (present: {graph_ids})')
    mounted_before = _mounted(kids)
    if graph_id in mounted_before:
        raise Refusal(f'entity {entity_id} already mounts graph id {graph_id}; refusing')
    element = _build_element(graph_id)
    new_payload = (payload.data or b'') + element
    replaced = False
    new_kids: list[gc.Field] = []
    for kid in kids:
        if kid.number == KIND3_PAYLOAD_FIELD and (not replaced):
            new_kids.append(gc.Field(kid.number, gc.WIRE_LENGTH, data=new_payload))
            replaced = True
            continue
        new_kids.append(kid)
    new_wrapper = gc.Field(COMPONENT_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(new_kids))
    wrapper_index = body.index(wrapper)
    new_body = body[:wrapper_index] + [new_wrapper] + body[wrapper_index + 1:]
    new_blob = _commit(container, top, table_index, entry_index, entries, new_body, entity_id)
    facts = {'entity': entity_id, 'graphId': graph_id, 'entityCount': len(_entity_ids(top)), 'mountedBefore': mounted_before, 'mountedAfter': mounted_before + [graph_id], 'element': element.hex(), 'elementBytes': len(element), 'byteDelta': len(new_blob) - len(blob)}
    return (new_blob, facts)


def unmount(blob: bytes, entity_id: int, graph_id: int) -> tuple[bytes, dict]:
    container, top = _level(blob)
    table_index, entry_index, entries, body, _entry = _locate(top, entity_id)
    wrapper, kids = _kind3_required(body)
    payload = _payload_field(kids)
    if payload is None:
        raise Refusal(f'entity {entity_id} is not mounted on graph id {graph_id}')
    mounted_before = _mounted(kids)
    if graph_id not in mounted_before:
        raise Refusal(f'entity {entity_id} is not mounted on graph id {graph_id}; refusing')
    removed = [e for e in gc.parse_fields(payload.data or b'') if _element_graph_id(e) == graph_id]
    kept = [e for e in gc.parse_fields(payload.data or b'') if _element_graph_id(e) != graph_id]
    if len(kept) != len(mounted_before) - 1:
        raise GraphMountError(f'unmount would remove {len(mounted_before) - len(kept)} elements')
    new_kids: list[gc.Field] = []
    replaced = False
    for kid in kids:
        if kid.number == KIND3_PAYLOAD_FIELD and (not replaced):
            new_kids.append(gc.Field(kid.number, gc.WIRE_LENGTH, data=gc.encode_fields(kept)))
            replaced = True
            continue
        new_kids.append(kid)
    new_wrapper = gc.Field(COMPONENT_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(new_kids))
    wrapper_index = body.index(wrapper)
    new_body = body[:wrapper_index] + [new_wrapper] + body[wrapper_index + 1:]
    new_blob = _commit(container, top, table_index, entry_index, entries, new_body, entity_id)
    facts = {'entity': entity_id, 'graphId': graph_id, 'entityCount': len(_entity_ids(top)), 'mountedBefore': mounted_before, 'mountedAfter': [g for g in mounted_before if g != graph_id], 'removedElementHex': gc.encode_fields([removed[0]]).hex() if removed else None, 'byteDelta': len(new_blob) - len(blob)}
    return (new_blob, facts)


def read_state(blob: bytes, entity_id: int) -> dict:
    _container, top = _level(blob)
    ids = _entity_ids(top)
    _table_index, _entry_index, _entries, body, _entry = _locate(top, entity_id)
    wrappers = _kind3_wrappers(body)
    if len(wrappers) > 1:
        raise Refusal(f'entity {entity_id} has {len(wrappers)} 6/kind3 wrappers')
    kind3_present = bool(wrappers)
    mounted: list[int] = []
    payload_field = None
    if wrappers:
        _wrapper, kids = wrappers[0]
        payload = _payload_field(kids)
        payload_field = payload.number if payload is not None else None
        mounted = _mounted(kids)
    return {'entityCount': len(ids), 'entityIds': ids, 'kind3Present': kind3_present, 'payloadField': payload_field, 'mounted': mounted}


def _entry_bytes(blob: bytes) -> list[tuple[int, bytes]]:
    _container, top = _level(blob)
    rows: list[tuple[int, bytes]] = []
    for field in top:
        if field.number != ENTITY_TABLE_FIELD or field.wire_type != gc.WIRE_LENGTH:
            continue
        for entry in gc.parse_fields(field.data or b''):
            body = gc.parse_fields(entry.data or b'')
            id_field = next((f for f in body if f.number == ENTRY_ID_FIELD and f.wire_type == gc.WIRE_VARINT), None)
            if id_field is None:
                raise GraphMountError('root field 5 entry has no field-1 id')
            rows.append((id_field.value or 0, gc.encode_fields([entry])))
    return rows


def _other_fields(blob: bytes) -> list[bytes]:
    _container, top = _level(blob)
    return [gc.encode_fields([f]) for f in top if not (f.number == ENTITY_TABLE_FIELD and f.wire_type == gc.WIRE_LENGTH)]


def _expected_edit(blob: bytes, entity_id: int, mounted: list[int]) -> bytes:
    container, top = _level(blob)
    ti, _, entries, body, entry = _locate(top, entity_id)
    wrapper, kids = _kind3_required(body)
    payload, elements = _elements(kids)
    if payload is None:
        raise GraphMountError('source has no field-13 payload')
    before = [_element_graph_id(e) for e in elements]
    if len(mounted) == len(before) + 1 and mounted[:-1] == before:
        if mounted[-1] in before or mounted[-1] not in _graph_ids(top):
            raise GraphMountError('duplicate or unknown graph id in expected append')
        replacement = (payload.data or b'') + _build_element(mounted[-1])
    elif len(mounted) == len(before) - 1:
        removed = [i for i, graph_id in enumerate(before) if graph_id not in mounted]
        if len(removed) != 1:
            raise GraphMountError('expected one unambiguous removal')
        i = removed[0]
        if before[:i] + before[i + 1:] != mounted:
            raise GraphMountError('removal would change the order of remaining graphs')
        replacement = gc.encode_fields(elements[:i] + elements[i + 1:])
    else:
        raise GraphMountError('expected a single graph append or removal')
    for raw, fields in ((container.payload, top), (top[ti].data, entries), (entry.data, body), (wrapper.data, kids), (payload.data, elements)):
        if gc.encode_fields(fields) != raw:
            raise GraphMountError('source path does not round-trip byte for byte')
    payload.data = replacement
    wrapper.data = gc.encode_fields(kids)
    entry.data = gc.encode_fields(body)
    top[ti].data = gc.encode_fields(entries)
    return _encode(container, top)


def verify_edit(src_blob: bytes, dst_blob: bytes, entity_id: int, expected_delta: int, expected_mounted: list[int]) -> list[str]:
    problems: list[str] = []
    delta = len(dst_blob) - len(src_blob)
    if delta != expected_delta:
        problems.append(f'file delta {delta:+d}, expected {expected_delta:+d}')
    try:
        if dst_blob != _expected_edit(src_blob, entity_id, expected_mounted):
            problems.append('bytes differ from the requested single graph edit')
    except GraphMountError as exc:
        problems.append(str(exc))
    src_rows = _entry_bytes(src_blob)
    dst_rows = _entry_bytes(dst_blob)
    src_ids = [row[0] for row in src_rows]
    dst_ids = [row[0] for row in dst_rows]
    if src_ids != dst_ids:
        problems.append(f'entity id list changed ({len(src_ids)} -> {len(dst_ids)})')
    if _other_fields(src_blob) != _other_fields(dst_blob):
        problems.append('a root field other than field 5 changed')
    for (sid, sbytes), (did, dbytes) in zip(src_rows, dst_rows):
        if sid != did:
            break
        if sid != entity_id and sbytes != dbytes:
            problems.append(f'entity {sid} entry changed')
    state = read_state(dst_blob, entity_id)
    if state['mounted'] != expected_mounted:
        problems.append(f"read-back mounted {state['mounted']}, expected {expected_mounted}")
    return problems
