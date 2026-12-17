from __future__ import annotations
import entity_edit as ee
import entity_geometry as eg
import gil_container as gc
NODE_GROUP = 6
NODE_KIND = 11
NODE_PAYLOAD_FIELD = 21
NODE_INFO_FIELD = 1
NODE_ID_FIELD = 1
NODE_FIELD_2 = 2
NODE_FIELD_3 = 3
NODE_DESCRIPTION_FIELD = 502
NODE_FIELD_504 = 504
NODE_NAME_FIELD = 505
SAMPLE_FIELD_504 = 1


class NodeError(ee.EntityEditError):
    pass


def _wrapper_kind(wrapper: gc.Field) -> int | None:
    if wrapper.wire_type != gc.WIRE_LENGTH or wrapper.data is None:
        return None
    kids = gc.parse_fields(wrapper.data)
    if kids and kids[0].number == 1 and (kids[0].wire_type == gc.WIRE_VARINT):
        return kids[0].value
    return None


def _node_indices(entry_fields: list[gc.Field]) -> list[int]:
    return [i for i, f in enumerate(entry_fields) if f.number == NODE_GROUP and _wrapper_kind(f) == NODE_KIND]


def _component_of(wrapper: gc.Field) -> bytes:
    kids = gc.parse_fields(wrapper.data or b'')
    payloads = [c for c in kids if c.number != 1]
    if len(payloads) != 1 or payloads[0].number != NODE_PAYLOAD_FIELD:
        raise NodeError(f'node wrapper payload fields are {[c.number for c in payloads]}, expected exactly [{NODE_PAYLOAD_FIELD}]')
    if payloads[0].wire_type != gc.WIRE_LENGTH:
        raise NodeError(f'node wrapper field {NODE_PAYLOAD_FIELD} is not a message')
    return payloads[0].data or b''


def _node_infos(component: bytes) -> list[bytes]:
    out = []
    for child in gc.parse_fields(component):
        if child.number == NODE_INFO_FIELD and child.wire_type == gc.WIRE_LENGTH:
            out.append(child.data or b'')
        else:
            raise NodeError(f'node component carries unexpected field {child.number} (wire {child.wire_type}); expected only repeated field {NODE_INFO_FIELD}')
    return out


def decode_node_info(data: bytes) -> dict:
    state = {'id': None, 'name': None, 'description': None, 'field2Hex': None, 'field3Hex': None, 'field504': None, 'rawHex': data.hex()}
    for child in gc.parse_fields(data):
        if child.number == NODE_ID_FIELD and child.wire_type == gc.WIRE_LENGTH:
            state['id'] = (child.data or b'').decode('utf-8')
        elif child.number == NODE_NAME_FIELD and child.wire_type == gc.WIRE_LENGTH:
            state['name'] = (child.data or b'').decode('utf-8')
        elif child.number == NODE_DESCRIPTION_FIELD and child.wire_type == gc.WIRE_LENGTH:
            state['description'] = (child.data or b'').decode('utf-8')
        elif child.number == NODE_FIELD_2 and child.wire_type == gc.WIRE_LENGTH:
            state['field2Hex'] = (child.data or b'').hex()
        elif child.number == NODE_FIELD_3 and child.wire_type == gc.WIRE_LENGTH:
            state['field3Hex'] = (child.data or b'').hex()
        elif child.number == NODE_FIELD_504 and child.wire_type == gc.WIRE_VARINT:
            state['field504'] = child.value
    return state


def _insert_ascending(fields: list[gc.Field], new_field: gc.Field) -> None:
    for i, f in enumerate(fields):
        if f.number > new_field.number:
            fields.insert(i, new_field)
            return
    fields.append(new_field)


def _text_field(number: int, text: str) -> gc.Field:
    return gc.Field(number, gc.WIRE_LENGTH, data=text.encode('utf-8'))


def _rewrite_node_info(data: bytes, node_id: str | None, name: str | None, description: str | None) -> bytes:
    fields = gc.parse_fields(data)
    wanted = {NODE_ID_FIELD: node_id, NODE_DESCRIPTION_FIELD: description, NODE_NAME_FIELD: name}
    out: list[gc.Field] = []
    replaced: set[int] = set()
    for child in fields:
        if child.number in wanted and wanted[child.number] is not None:
            if child.wire_type != gc.WIRE_LENGTH:
                raise NodeError(f'NodeInfo field {child.number} is wire type {child.wire_type}, not a string')
            if child.number in replaced:
                raise NodeError(f'NodeInfo carries field {child.number} more than once')
            out.append(_text_field(child.number, wanted[child.number]))
            replaced.add(child.number)
        else:
            out.append(child)
    for number in (NODE_ID_FIELD, NODE_DESCRIPTION_FIELD, NODE_NAME_FIELD):
        if wanted[number] is not None and number not in replaced:
            _insert_ascending(out, _text_field(number, wanted[number]))
    return gc.encode_fields(out)


def _new_node_info(node_id: str, name: str, description: str) -> bytes:
    return gc.encode_fields([_text_field(NODE_ID_FIELD, node_id), gc.Field(NODE_FIELD_2, gc.WIRE_LENGTH, data=b''), gc.Field(NODE_FIELD_3, gc.WIRE_LENGTH, data=b''), _text_field(NODE_DESCRIPTION_FIELD, description), gc.Field(NODE_FIELD_504, gc.WIRE_VARINT, value=SAMPLE_FIELD_504), _text_field(NODE_NAME_FIELD, name)])


def _new_wrapper(node_id: str, name: str, description: str) -> gc.Field:
    component = gc.encode_fields([gc.Field(NODE_INFO_FIELD, gc.WIRE_LENGTH, data=_new_node_info(node_id, name, description))])
    wrapper = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=NODE_KIND), gc.Field(NODE_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=component)])
    return gc.Field(NODE_GROUP, gc.WIRE_LENGTH, data=wrapper)


def _insert_group6_wrapper(fields: list[gc.Field], new_field: gc.Field) -> None:
    group_indices = [i for i, f in enumerate(fields) if f.number == NODE_GROUP]
    if group_indices:
        for i in group_indices:
            kind = _wrapper_kind(fields[i])
            if kind is not None and kind > NODE_KIND:
                fields.insert(i, new_field)
                return
        fields.insert(group_indices[-1] + 1, new_field)
        return
    for i, f in enumerate(fields):
        if f.number > NODE_GROUP:
            fields.insert(i, new_field)
            return
    fields.append(new_field)


def _set_in_body(body: bytes, node_id: str, name: str | None, description: str | None, node_index: int | None) -> bytes:
    fields = gc.parse_fields(body)
    indices = _node_indices(fields)
    if len(indices) > 1:
        raise NodeError(f'record carries {len(indices)} kind-11 wrappers; refusing to guess which to edit')
    if not indices:
        if name is None or description is None:
            raise NodeError('entity has no kind-11 wrapper; appending one needs --name and --description (the sample shape always carries both)')
        _insert_group6_wrapper(fields, _new_wrapper(node_id, name, description))
        return gc.encode_fields(fields)
    at = indices[0]
    wrapper_fields = gc.parse_fields(fields[at].data or b'')
    component = None
    out: list[gc.Field] = []
    for child in wrapper_fields:
        if child.number == NODE_PAYLOAD_FIELD:
            if child.wire_type != gc.WIRE_LENGTH:
                raise NodeError(f'node wrapper field {NODE_PAYLOAD_FIELD} is not a message')
            component = child.data or b''
            out.append(child)
        else:
            out.append(child)
    if component is None:
        raise NodeError(f'node wrapper has no field {NODE_PAYLOAD_FIELD} payload')
    infos = _node_infos(component)
    if not infos:
        if name is None or description is None:
            raise NodeError('node component is empty; appending a NodeInfo needs --name and --description')
        infos = [_new_node_info(node_id, name, description)]
    else:
        if len(infos) > 1 and node_index is None:
            raise NodeError(f'entity carries {len(infos)} attachment nodes; pass --node-index 0..{len(infos) - 1}')
        index = 0 if node_index is None else node_index
        if not 0 <= index < len(infos):
            raise NodeError(f'--node-index {index} is out of range for {len(infos)} attachment nodes')
        infos = [_rewrite_node_info(info, node_id, name, description) if i == index else info for i, info in enumerate(infos)]
    new_component = gc.encode_fields([gc.Field(NODE_INFO_FIELD, gc.WIRE_LENGTH, data=info) for info in infos])
    rebuilt: list[gc.Field] = []
    replaced = False
    for child in out:
        if child.number == NODE_PAYLOAD_FIELD:
            rebuilt.append(gc.Field(NODE_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=new_component))
            replaced = True
        else:
            rebuilt.append(child)
    if not replaced:
        rebuilt.append(gc.Field(NODE_PAYLOAD_FIELD, gc.WIRE_LENGTH, data=new_component))
    fields[at] = gc.Field(NODE_GROUP, gc.WIRE_LENGTH, data=gc.encode_fields(rebuilt))
    return gc.encode_fields(fields)


def _edit_record(blob: bytes, entity_id: int, rewrite) -> tuple[bytes, dict]:
    container = ee._level_payload(blob)
    top = gc.parse_fields(container.payload)
    index = ee._table_field(top)
    entries = gc.parse_fields(top[index].data or b'')
    matches = [i for i, e in enumerate(entries) if ee._entry_id(e) == entity_id]
    if not matches:
        raise NodeError(f'entity {entity_id} not present in root field 5')
    if len(matches) > 1:
        raise NodeError(f'entity {entity_id} appears {len(matches)} times; refusing to guess')
    at = matches[0]
    body = entries[at].data or b''
    before = _node_state(body)
    new_body = rewrite(body)
    check = gc.parse_fields(new_body)
    if not any((f.number == eg.ENTRY_ID_FIELD for f in check)):
        raise NodeError('edited record lost its id field')
    entries[at] = gc.Field(ee.ENTITY_ENTRY_FIELD, gc.WIRE_LENGTH, data=new_body)
    top[index] = gc.Field(eg.ENTITY_TABLE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(entries))
    return (ee._rebuild(container, gc.encode_fields(top)), {'before': before})


def _node_state(body: bytes) -> dict:
    fields = gc.parse_fields(body)
    indices = _node_indices(fields)
    if not indices:
        return {'present': False, 'nodes': []}
    if len(indices) > 1:
        raise NodeError(f'record carries {len(indices)} kind-11 wrappers')
    component = _component_of(fields[indices[0]])
    infos = _node_infos(component)
    nodes = []
    for i, info in enumerate(infos):
        state = decode_node_info(info)
        state['index'] = i
        nodes.append(state)
    return {'present': True, 'nodes': nodes}
