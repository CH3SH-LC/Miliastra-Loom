from __future__ import annotations
import graph_ops as g
from graph_ops import _m, _v, _raw, _text, dv, gc
VERSION = 'lesson-v1'
GRAPH_KIND = 20002
TARGET = 200124
ROLE_BASE = ((300000, 20000), (300001, 20000), (200124, 20002), (300005, 20000))
REF_FIELDS = (1, 2, 7, 9)
BIND_FIELDS = (101, 102, 101, 108)
BIND_IDS = (1001, 1002, 1001, 1006)
FIRST_OFFSETS = (1, 4, 9, 13)
PARAM_OFFSET = 17


def _ref(role, ids, field=1):
    base, kind = ROLE_BASE[role]
    return _m(field, _v(1, 10001), _v(2, kind), _v(3, 22001), _v(5, ids[role]))


def _label(role, name, pin_id):
    base, kind = ROLE_BASE[role]
    label = g._port(base, kind, 5, 1 if role == 2 else 0)['name']
    if role == 2:
        nested = _m(2, _v(1, 5), _v(2, 1), _m(4, _v(1, 2), _m(101, _v(2, 9))), _m(105, _text(1, name)))
        return _m(106, _text(1, label), _v(2, 1), _m(3, _v(1, 5), _v(2, 1)), _m(4, _v(1, 5), nested, _v(4, 9), _v(6, 1), _m(7, _v(1, 4))), _m(5, _v(1, 6), _v(2, 1)), _v(8, pin_id))
    nested = _m(2, _v(1, 5), _v(2, 1), _m(4, _v(1, 1), _m(100)), _m(105, _text(1, name)))
    return _m(106, _text(1, label), _m(4, _v(1, 5), nested, _v(6, 1), _m(7, _v(1, 4))), _m(5, _v(1, 6), _v(2, 1)), _v(8, pin_id))


def _param_port(role, name, pin_id):
    c = g._compiler()
    sig = c._graph_pin_sig(4 if role == 1 else 3, 3 if role == 1 else 1 if role == 3 else 0)
    return _m(103 if role == 1 else 102, _text(1, name), _v(2, 1), _raw(3, sig), _m(4, _v(3, 1), _v(4, 1)), _v(8, pin_id))


def _definition(role, name, index, ids, first_pin, param_pin, parameter):
    c = g._compiler()
    base, kind = ROLE_BASE[role]
    if role == 2:
        mirror = _m(2, _v(1, 10001), _v(2, 20002), _v(3, 22000), _v(5, 2000))
    else:
        mirror = _ref(role, ids, 2)
    header = _m(4, _ref(role, ids), mirror, _m(4), _v(5, index))
    ports = []
    if role == 0:
        ports.append(_m(100, _v(2, 1), _m(3, _v(1, 1)), _m(4), _v(8, first_pin)))
        ports.append(_m(101, _v(2, 1), _m(3, _v(1, 2)), _m(4), _v(8, first_pin + 1)))
        if parameter is not None:
            ports.append(_param_port(0, parameter, param_pin))
        ports.append(_label(0, name, first_pin + 2))
    elif role == 1:
        ports.append(_m(101, _v(2, 1), _m(3, _v(1, 2)), _m(4), _v(8, first_pin)))
        for n in range(3):
            port = g._port(300001, 20000, 4, n)
            tag = port['serverParamType']
            storage = [_v(1, 1)] if n == 1 else []
            ports.append(_m(103, _text(1, port['name']), _v(2, 1), _raw(3, c._graph_pin_sig(4, n)), _m(4, *storage, _v(3, tag), _v(4, tag)), _v(8, first_pin + 2 + n)))
        if parameter is not None:
            ports.append(_param_port(1, parameter, param_pin))
        ports.append(_label(1, name, first_pin + 1))
    elif role == 2:
        ports.append(_m(100, _v(2, 1), _m(3, _v(1, 1)), _m(4), _v(8, first_pin)))
        ports.append(_m(101, _v(2, 1), _m(3, _v(1, 2)), _m(4), _v(8, first_pin + 1)))
        if parameter is not None:
            ports.append(_param_port(2, parameter, param_pin))
        ports.append(_m(106, _v(2, 1), _m(3, _v(1, 5)), _m(4, _v(1, 2), _v(4, 3)), _m(5, _v(1, 5), _v(2, 1), _m(100, _v(1, 200124))), _v(8, first_pin + 2)))
        ports.append(_label(2, name, first_pin + 3))
    else:
        ports.append(_m(100, _v(2, 1), _m(3, _v(1, 1)), _m(4), _v(8, first_pin)))
        ports.append(_m(101, _v(2, 1), _m(3, _v(1, 2)), _m(4), _v(8, first_pin + 1)))
        target = g._port(300005, 20000, 3, 0)
        ports.append(_m(102, _text(1, target['name']), _v(2, 1), _raw(3, c._graph_pin_sig(3, 0)), _m(4, _v(3, 1), _v(4, 1)), _v(8, first_pin + 3)))
        if parameter is not None:
            ports.append(_param_port(3, parameter, param_pin))
        ports.append(_label(3, name, first_pin + 2))
    roles = ((1, 2, 3), (0, 2, 3), (1, 0, 3), (0, 2, 1))[role]
    binding = _m(BIND_FIELDS[role], _text(1, name), *(_ref(target, ids, i) for i, target in enumerate(roles, 2)))
    category = 2 if role == 1 else 1
    return _m(2, _m(1, header, *ports, _m(107, _v(1, BIND_IDS[role]), binding), _text(200, g._specs()[f'{base}:{kind}']['name']), _v(203, category), _v(204, 8)))


def _body_by_id(children):
    result = {}
    for block in children:
        if block.number != 2:
            continue
        body = dv.msg(block.children(), 1)
        header = dv.msg(body, 4)
        uid = dv.num(dv.msg(header, 1), 5)
        if not uid or uid in result:
            raise ValueError('invalid or duplicate node definition')
        result[uid] = body
    return result


def _entry(children, name):
    directory = dv.msg(children, 5) if any((f.number == 5 for f in children)) else []
    found = None
    for field in directory:
        if field.number != 3:
            continue
        if g._string(field.children(), 3) == name:
            if found is not None:
                raise ValueError('duplicate signal directory entry')
            found = field.children()
    if found is None:
        raise ValueError(f'missing signal {name!r}')
    return found


def _validate_group(children, signals, name):
    entry = _entry(children, name)
    signal = signals[name]
    ids = list(signal['definitionIds'])
    fourth = dv.num(dv.msg(entry, 9), 5, 0)
    if not fourth:
        raise ValueError('signal lacks the observed fourth (300005 base) definition')
    if len(ids) != 4 or ids[3] != fourth or len(set(ids)) != 4:
        raise ValueError('duplicate custom definition ID in signal group')
    bodies = _body_by_id(children)
    index = signal['index']
    used_pins = set()
    refs = [f.data for f in dv.msg(children, 5) if f.number == 2]
    for role, uid in enumerate(ids):
        if uid not in bodies:
            raise ValueError('signal definition missing')
        body = bodies[uid]
        header = dv.msg(body, 4)
        if dv.num(header, 5) != index:
            raise ValueError('signal index mismatch between directory and definition')
        expected_ref = _ref(role, ids)
        if refs.count(expected_ref.data) != 1:
            raise ValueError('missing or duplicated directory reference')
        if gc.encode_fields(dv.msg(header, 1)) != expected_ref.data:
            raise ValueError('signal definition self reference mismatch')
        if role == 2:
            expected_mirror = _m(2, _v(1, 10001), _v(2, 20002), _v(3, 22000), _v(5, 2000))
        else:
            expected_mirror = expected_ref
        if gc.encode_fields(dv.msg(header, 2)) != expected_mirror.data:
            raise ValueError('signal definition mirror mismatch')
        if gc.encode_fields(dv.msg(entry, REF_FIELDS[role])) != expected_ref.data:
            raise ValueError('signal directory reference mismatch')
        binding = dv.msg(dv.msg(body, 107), BIND_FIELDS[role])
        if g._string(binding, 1) != name:
            raise ValueError('signal binding name mismatch')
        order = {0: (1, 2, 3), 1: (0, 2, 3), 2: (1, 0, 3), 3: (0, 2, 1)}[role]
        for out_field, target_role in zip((2, 3, 4), order):
            got = dv.msg(binding, out_field)
            want = _ref(target_role, ids)
            if gc.encode_fields(got) != want.data:
                raise ValueError('sender/receiver binding cross-reference mismatch')
        for field in body:
            if 100 <= field.number <= 106:
                pin = dv.num(field.children(), 8)
                if not pin or pin in used_pins:
                    raise ValueError('duplicate custom signal pin ID')
                used_pins.add(pin)
        if dv.num(dv.msg(bodies[uid], 107), 1) != BIND_IDS[role]:
            raise ValueError('signal binding selector mismatch')
    for p in (f.children() for f in entry if f.number == 4):
        pname = g._string(p, 1)
        ptype = dv.num(p, 2)
        if ptype not in (1,):
            raise ValueError('lesson-v1 only supports the observed entity parameter')
        for role, uid in enumerate(ids):
            pin_id = dv.num(p, 4 + role)
            matches = [f for f in bodies[uid] if f.number in (102, 103) and dv.num(f.children(), 8) == pin_id]
            if len(matches) != 1 or g._string(matches[0].children(), 1) != pname:
                raise ValueError('parameter pin ID mismatch in signal definition')
    body2 = bodies[ids[2]]
    names = [f for f in body2 if f.number == 106]
    if [dv.num(f.children(), 8) for f in names] != [signal['pins'][2][106] - 1, signal['pins'][2][106]]:
        raise ValueError('unexpected role-2 signal pin layout')
    selector = names[0].children()
    if dv.num(dv.msg(dv.msg(selector, 5), 100), 1, 0) != TARGET:
        raise ValueError('selector does not select base definition 200124')
    return ids


def _info(children, signals, name):
    entries = _entry(children, name)
    signal = signals[name]
    ids = _validate_group(children, signals, name)
    body2 = _body_by_id(children)[ids[2]]
    label_pins = [f for f in body2 if f.number == 106]
    selector_pin = dv.num(label_pins[0].children(), 8)
    label_pin = dv.num(label_pins[1].children(), 8)
    params_dir = [f.children() for f in entries if f.number == 4]
    parameters = [{'name': g._string(p, 1), 'typeId': dv.num(p, 2)} for p in params_dir]
    param_pin = dv.num(params_dir[0], 6, 0) if params_dir else None
    return {'name': name, 'index': signal['index'], 'ids': ids, 'parameters': parameters, 'selectorPin': selector_pin, 'labelPin': label_pin, 'paramPin': param_pin}


def _register(data, name, parameters):
    children = g._table(data)
    signals, last_id, last_pin, last_index = g._signal_index(children)
    if name in signals:
        raise ValueError('signal already exists')
    ids = [last_id + i for i in (1, 2, 3, 4)]
    if ids[-1] >= 1879048191 or last_pin + 24 > 4294967295 or last_index + 1 > 4294967295:
        raise ValueError('custom signal ID space exceeded')
    index = max(3, last_index + 1)
    parameter = parameters[0]['name'] if parameters else None
    defs = [_definition(role, name, index, ids, last_pin + FIRST_OFFSETS[role], last_pin + PARAM_OFFSET + role if parameter is not None else None, parameter) for role in (0, 1, 3, 2)]
    directory = dv.msg(children, 5) if any((f.number == 5 for f in children)) else []
    directory.extend((_ref(role, ids, 2) for role in range(4)))
    args = []
    if parameter is not None:
        args = [_m(4, _text(1, parameter), _v(2, 1), _v(3, 1), *[_v(4 + role, last_pin + PARAM_OFFSET + role) for role in range(4)])]
    directory.append(_m(3, _ref(0, ids), _ref(1, ids, 2), _text(3, name), *args, _v(6, index), _ref(2, ids, 7), _ref(3, ids, 9)))
    others = [f for f in children if f.number != 5]
    for field in [*defs, _m(5, *sorted(directory, key=lambda f: f.number))]:
        at = next((i for i, f in enumerate(others) if f.number > field.number), len(others))
        others.insert(at, field)
    container = gc.decode_container(data)
    top = gc.parse_fields(container.payload)
    if not any((f.number == g.ng.NODEGRAPH_FIELD for f in top)):
        top.append(_m(g.ng.NODEGRAPH_FIELD))
        top.sort(key=lambda f: f.number)
    top[g.ng._table_index(top)] = _m(g.ng.NODEGRAPH_FIELD, *others)
    return g.ng._rebuild(container, gc.encode_fields(top))


def _normalize_parameters(raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError('parameters must be a list')
    if not raw:
        return []
    if len(raw) != 1 or not isinstance(raw[0], dict):
        raise ValueError('lesson-v1 supports zero parameters or one entity parameter')
    g._keys(raw[0], ('name', 'type'))
    name = raw[0]['name']
    if not isinstance(name, str) or not name.strip() or '\x00' in name:
        raise ValueError('invalid parameter name')
    if raw[0]['type'] != 'entity':
        raise ValueError('lesson-v1 only supports the observed entity parameter (typeId 1)')
    return [{'name': name, 'typeId': 1}]


def _ordinary_node(index, definition, x, y):
    c = g._compiler()
    mirror = c._kind_mirror_declaration(GRAPH_KIND, definition)['mirrorDefinitionId']
    children = [_v(1, index), _raw(2, c._graph_kind_record(definition, GRAPH_KIND)), _raw(3, c._graph_kind_record(mirror, GRAPH_KIND))]
    sig = c._graph_pin_sig(4, 0)
    children.append(_m(4, _raw(1, sig), _raw(2, sig), _m(3, _v(1, 1), _raw(4, c._kind_slot_bytes(1)), _m(101)), _v(4, 1)))
    if x:
        children.append(gc.Field(5, gc.WIRE_32BIT, value=c._graph_float32_bits(x)))
    if y:
        children.append(gc.Field(6, gc.WIRE_32BIT, value=c._graph_float32_bits(y)))
    return _m(3, *children)


def _target_node(index, signal, x, y, has_parameter):
    c = g._compiler()
    ids = signal['ids']
    children = [_v(1, index), _m(2, _v(1, 10001), _v(2, GRAPH_KIND), _v(3, 22001), _v(5, ids[2])), _m(3, _v(1, 10001), _v(2, GRAPH_KIND), _v(3, 22000), _v(5, 2000))]
    if has_parameter:
        sig = c._graph_pin_sig(3, 0)
        children.append(_m(4, _raw(1, sig), _raw(2, sig), c._kind_type_declaration(1), _v(4, 1), _raw(5, c._graph_connection(1, 4, 0)), _v(7, signal['paramPin'])))
    sig = c._graph_pin_sig(5, 0)
    selector_record = _m(3, _v(1, 2), _m(4, _v(1, 2), _m(101, _v(2, 3))), _m(102))
    children.append(_m(4, _raw(1, sig), _raw(2, sig), selector_record, _v(4, 3), _m(6, _v(1, 5), _v(2, 1), _m(100, _v(1, TARGET))), _v(7, signal['selectorPin'])))
    sig = c._graph_pin_sig(5, 1)
    name_record = _m(3, _v(1, 5), _v(2, 1), _m(4, _v(1, 2), _m(101, _v(2, 9))), _m(105, _text(1, signal['name'])))
    children.append(_m(4, _raw(1, sig), _raw(2, sig), name_record, _v(4, 9), _m(6, _v(1, 6), _v(2, 1)), _v(7, signal['labelPin'])))
    if x:
        children.append(gc.Field(5, gc.WIRE_32BIT, value=c._graph_float32_bits(x)))
    if y:
        children.append(gc.Field(6, gc.WIRE_32BIT, value=c._graph_float32_bits(y)))
    children.append(_v(9, signal['index']))
    return _m(3, *children)


def _readback(result, graph_id, name, signal, expected_nodes, expected_edges):
    table, _, exact = g.ng.read_level_table(result)
    if not exact:
        raise ValueError('created graph table is not byte-stable')
    record = g._record(result, graph_id)
    if (record.name, record.header[2], len(record.nodes)) != (name, GRAPH_KIND, expected_nodes):
        raise ValueError('graph name, kind or node count mismatch on readback')
    if record.nodes[-1].definition_id != signal['ids'][2]:
        raise ValueError('target instance does not use the dynamic registered definition ID')
    if record.nodes[-1].second_kind_id != 2000:
        raise ValueError('target instance mirror definition mismatch')
    if any((n.definition_id >= 1610612736 for n in record.nodes[:-1])):
        raise ValueError('unexpected custom node before target')
    actual_edges = []
    for node in record.nodes:
        for edge in g.edges.parse_connections(node):
            if not edge.signature_mirrored:
                raise ValueError('edge pin signature mismatch')
            actual_edges.append((edge.source_node, edge.source_kind, edge.source_index, edge.target_node, edge.target_kind, edge.target_index))
    planned = []
    for link in expected_edges:
        kind = link.get('kind', 'exec')
        planned.append((link['from'][0], 2 if kind == 'exec' else 4, link['from'][1], link['to'][0], 1 if kind == 'exec' else 3, link['to'][1]))
    if sorted(actual_edges) != sorted(planned):
        raise ValueError('edge readback mismatch')
    target = record.nodes[-1]
    fields = target.fields
    if dv.num(fields, 9) != signal['index']:
        raise ValueError('target instance signal index mismatch')
    ref2 = dv.msg(fields, 2)
    ref3 = dv.msg(fields, 3)
    if dv.num(ref2, 1) != 10001 or dv.num(ref2, 2) != GRAPH_KIND or dv.num(ref2, 3) != 22001 or (dv.num(ref2, 5) != signal['ids'][2]):
        raise ValueError('target instance definition reference mismatch')
    if dv.num(ref3, 1) != 10001 or dv.num(ref3, 2) != GRAPH_KIND or dv.num(ref3, 3) != 22000 or (dv.num(ref3, 5) != 2000):
        raise ValueError('target instance mirror reference mismatch')
    pins = {}
    for pin in (f for f in fields if f.number == 4):
        pins[g._pin_key(pin)] = pin.children()
    selector = pins.get((5, 0))
    label = pins.get((5, 1))
    if selector is None or label is None:
        raise ValueError('target selector or signal-name pin missing')
    if dv.num(selector, 7) != signal['selectorPin'] or dv.num(selector, 4) != 3:
        raise ValueError('target selector binding mismatch')
    if dv.num(dv.msg(dv.msg(selector, 6), 100), 1, 0) != TARGET:
        raise ValueError('target selector does not name base definition 200124')
    if dv.num(label, 7) != signal['labelPin'] or dv.num(label, 4) != 9:
        raise ValueError('target signal-name binding mismatch')
    if g._string(dv.msg(dv.msg(label, 3), 105), 1) != signal['name']:
        raise ValueError('target signal-name literal mismatch')
    if signal['parameters']:
        if len(signal['parameters']) != 1:
            raise ValueError('unsupported parameter count')
        param = pins.get((3, 0))
        if param is None or dv.num(param, 7) != signal['paramPin'] or dv.num(param, 4) != 1:
            raise ValueError('target parameter pin binding mismatch')
        conn = [e for e in actual_edges if e[3] == target.index and e[4] == 3 and (e[5] == 0)]
        if len(conn) != 1 or conn[0][:3] != (1, 4, 0):
            raise ValueError('target parameter is not wired to the actual source port')
    return len(actual_edges)


def create(data, op):
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError('data must be bytes')
    data = bytes(data)
    if not isinstance(op, dict):
        raise ValueError('operation must be an object')
    g._keys(op, ('op', 'graphKind', 'name', 'graphId', 'nodes', 'edges', 'typedSignal'), ('parameters',))
    if op['op'] != 'graph.create' or op['typedSignal'] != VERSION:
        raise ValueError('typedSignal lesson-v1 requires graph.create')
    if op['graphKind'] == 20000:
        return _server(data, op)
    if op['graphKind'] != GRAPH_KIND:
        raise ValueError('lesson-v1 currently supports graphKind 20002 with base target 200124')
    if g._mode(data) != 'beyond':
        raise ValueError('lesson-v1 requires the overlimit (beyond) level image')
    name = op['name']
    if not isinstance(name, str) or not name.strip() or '\x00' in name:
        raise ValueError('invalid graph name')
    graph_id = g._integer(op['graphId'], 'graphId', 1082130433, 1086324735)
    table, _, exact = g.ng.read_level_table(data)
    if not exact or graph_id in table.graph_ids:
        raise ValueError('level does not round-trip or graphId already exists')
    if graph_id == gc.parse_level(gc.decode_container(data).payload).level_id:
        raise ValueError('graphId conflicts with the level ID')
    nodes = op['nodes']
    edges = op['edges']
    if not isinstance(nodes, list) or not nodes or (not isinstance(edges, list)):
        raise ValueError('nodes must be a nonempty array and edges an array')
    for item in nodes:
        if not isinstance(item, dict):
            raise ValueError('node must be an object')
    g._keys(nodes[-1], ('def', 'signal'), ('x', 'y'))
    if nodes[-1]['def'] != TARGET:
        raise ValueError('last node must use base definition 200124 in graphKind 20002')
    signal_name = nodes[-1]['signal']
    if not isinstance(signal_name, str) or not signal_name.strip() or '\x00' in signal_name:
        raise ValueError('target node needs a non-empty signal name')
    if len(nodes) == 2:
        g._keys(nodes[0], ('def',), ('x', 'y'))
        if nodes[0]['def'] != 200033:
            raise ValueError('lesson-v1 only supports optional upstream data node 200033')
        if any(('signal' in n for n in nodes[:-1])):
            raise ValueError('only the target node may be signal-bound')
        expected_edges = [{'kind': 'data', 'from': [1, 0], 'to': [2, 0]}]
        if edges != expected_edges:
            raise ValueError('parameterized example requires exactly data edge [1,0] -> [2,0]')
        has_parameter = True
    elif len(nodes) == 1:
        if edges:
            raise ValueError('a single target node has no valid edge endpoints')
        has_parameter = False
    else:
        raise ValueError('lesson-v1 supports one target node or 200033 -> 200124')
    requested = _normalize_parameters(op.get('parameters', []))
    if bool(requested) != has_parameter:
        raise ValueError('parameter declaration and upstream data edge disagree')
    children = g._table(data)
    signals, _, _, _ = g._signal_index(children)
    if signal_name in signals:
        signal = _info(children, signals, signal_name)
        if [(p['name'], p['typeId']) for p in signal['parameters']] != [(p['name'], p['typeId']) for p in requested]:
            raise ValueError('existing signal has a different parameter declaration')
    else:
        registered = _register(data, signal_name, requested)
        children = g._table(registered)
        signals, _, _, _ = g._signal_index(children)
        signal = _info(children, signals, signal_name)
        data = registered
    if [(p['name'], p['typeId']) for p in signal['parameters']] != [(p['name'], p['typeId']) for p in requested]:
        raise ValueError('signal parameter declaration mismatch on readback')
    c = g._compiler()
    fields = []
    for i, item in enumerate(nodes, 1):
        x = g._number(item.get('x', 300 * (i - 1)))
        y = g._number(item.get('y', 0))
        if i < len(nodes):
            fields.append(_ordinary_node(i, item['def'], x, y))
        else:
            fields.append(_target_node(i, signal, x, y, has_parameter))
    header = _m(1, _v(1, 10000), _v(2, GRAPH_KIND), _v(3, 21001), _v(5, graph_id))
    body = [header, _text(2, name), *fields, _v(100, 1)]
    entry = _m(1, _m(1, *body))
    result = c._insert_graph_record(data, entry)
    edge_count = _readback(result, graph_id, name, signal, len(nodes), edges)
    report = {'graphId': graph_id, 'name': name, 'graphKind': GRAPH_KIND, 'nodes': len(nodes), 'edges': edge_count, 'constants': 0, 'runtimeVerified': False, 'signalBindings': [{'nodeId': len(nodes), 'definitionId': signal['ids'][2], 'baseDefinitionId': TARGET, 'signal': signal_name}], 'signalIndex': signal['index'], 'signalDefinitionIds': signal['ids']}
    return (result, report)


def _server(data, op):
    if g._mode(data) != 'beyond' or op.get('parameters', []) != []:
        raise ValueError('300005 supports only a Beyond player target and no extra parameter')
    gid = g._integer(op['graphId'], 'server graphId', 1073741825, 1077936127)
    table, _, exact = g.ng.read_level_table(data)
    if not exact or gid in table.graph_ids or gid == gc.parse_level(gc.decode_container(data).payload).level_id:
        raise ValueError('duplicate ID or unstable level')
    nodes = op['nodes']
    if not isinstance(nodes, list) or len(nodes) != 2:
        raise ValueError('expected a player interaction trigger and an experimental signal sender')
    g._keys(nodes[0], ('def',), ('x', 'y'))
    g._keys(nodes[1], ('def', 'signal', 'experimental'), ('x', 'y'))
    if g._integer(nodes[0]['def'], 'trigger') != 826 or g._integer(nodes[1]['def'], 'sender') != 300005 or nodes[1]['experimental'] is not True:
        raise ValueError('300005 needs the 826 player event and explicit experimental=true')
    edges = op['edges']
    if not isinstance(edges, list) or len(edges) != 2:
        raise ValueError('expected both execution and player data wires')
    styles = set()
    for edge in edges:
        g._keys(edge, ('kind', 'from', 'to'))
        if edge['kind'] not in ('exec', 'data') or edge['from'] != [1, 0] or edge['to'] != [2, 0] or any((type(i) is not int for i in edge['from'] + edge['to'])):
            raise ValueError('unsupported experimental sender wire')
        styles.add(edge['kind'])
    if len(styles) != 2:
        raise ValueError('duplicate sender wire')
    name, label = (g._scalar('string', nodes[1]['signal']), g._scalar('string', op['name']))
    if not name.strip() or not label.strip():
        raise ValueError('empty signal or graph name')
    g._definition(826, 20000, 'beyond')
    if g._port(826, 20000, 4, 0)['serverParamType'] != 1 or g._port(300005, 20000, 3, 0)['serverParamType'] != 1:
        raise ValueError('unexpected event player or target type')
    if name not in g._signal_index(g._table(data))[0]:
        data = _register(data, name, [])
    children = g._table(data)
    group = _info(children, g._signal_index(children)[0], name)
    ids, index = (group['ids'], group['index'])
    if group['parameters']:
        raise ValueError('existing signal has parameters')
    body = _body_by_id(children)[ids[3]]
    trigger_pin = dv.num(dv.msg(body, 100), 8)
    if body != dv.msg(_definition(3, name, index, ids, trigger_pin, None, None).children(), 1):
        raise ValueError('300005 declaration differs from the measured template')
    target_pin, name_pin = (dv.num(dv.msg(body, n), 8) for n in (102, 106))
    c = g._compiler()

    def coords(i):
        for field, key in ((5, 'x'), (6, 'y')):
            value = g._number(nodes[i].get(key, 300 * i if key == 'x' else 0))
            if value:
                yield gc.Field(field, gc.WIRE_32BIT, value=c._graph_float32_bits(value))
    event_ref = c._graph_kind_record(826, 20000)
    start = _m(3, _v(1, 1), _raw(2, event_ref), _raw(3, event_ref), _m(4, _m(1, _v(1, 2)), _m(2, _v(1, 2)), _raw(5, c._graph_connection(2, 1, 0))), *coords(0))
    target = _m(4, _m(1, _v(1, 3)), _m(2, _v(1, 3)), _v(4, 1), _raw(5, c._graph_connection(1, 4, 0)), _v(7, target_pin))
    signal_label = _m(4, _m(1, _v(1, 5)), _m(3, _v(1, 5), _v(2, 1), _m(4, _v(1, 1), _m(100)), _m(105, _text(1, name))), _m(6, _v(1, 6), _v(2, 1)), _v(7, name_pin))
    sender = _m(3, _v(1, 2), _ref(3, ids, 2), _ref(3, ids, 3), target, signal_label, *coords(1), _v(9, index))
    graph_head = _m(1, _v(1, 10000), _v(2, 20000), _v(3, 21001), _v(5, gid))
    out = c._insert_graph_record(data, _m(1, _m(1, graph_head, _text(2, label), start, sender)))
    record = g._record(out, gid)
    if (record.header[2], record.name) != (20000, label) or [(n.index, n.definition_id, n.second_kind_id) for n in record.nodes] != [(1, 826, 826), (2, ids[3], ids[3])]:
        raise ValueError('experimental sender identity mismatch')
    wires = [(e.source_node, e.source_kind, e.source_index, e.target_node, e.target_kind, e.target_index) for n in record.nodes for e in g.edges.parse_connections(n) if e.signature_mirrored]
    if wires != [(1, 2, 0, 2, 1, 0), (1, 4, 0, 2, 3, 0)]:
        raise ValueError('experimental player or execution edge mismatch')
    f = record.nodes[1].fields
    instance = {g._pin_key(p): p.children() for p in f if p.number == 4}
    if dv.num(f, 9) != index or dv.num(instance[3, 0], 7) != target_pin or dv.num(instance[3, 0], 4) != 1 or (dv.num(instance[5, 0], 7) != name_pin) or (g._string(dv.msg(dv.msg(instance[5, 0], 3), 105), 1) != name):
        raise ValueError('300005 player or signal label binding mismatch')
    after = g._table(out)
    if _info(after, g._signal_index(after)[0], name) != group:
        raise ValueError('signal directory changed')
    return (out, {'graphId': gid, 'graphKind': 20000, 'name': label, 'nodes': 2, 'edges': 2, 'constants': 0, 'runtimeVerified': False, 'experimental': True, 'warnings': ['300005 的四联登记有官方样本，实例由同类服务器控制与数据引脚推断。尚无原生实例。'], 'signalIndex': index, 'signalDefinitionIds': ids, 'signalBindings': [{'nodeId': 2, 'definitionId': ids[3], 'baseDefinitionId': 300005, 'signal': name, 'experimental': True}]})
