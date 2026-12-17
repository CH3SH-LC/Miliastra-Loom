from __future__ import annotations
from contracts import load, pairs
from functools import lru_cache
import graph_ops as g
from graph_ops import gc, dv, _m, _raw, _v
VERSION = 'int32-v1'
KINDS = (20001, 20002, 20007)
LISTS = {200049, 200191}
MAPS = set(range(200152, 200160)) | set(range(200228, 200236))
MAP_MAKERS = {200152, 200228}
MAP_FROM_LISTS = {200153, 200229}
ENUM_MATCH = {200005, 200178}
CONVERT = {200022, 200189}
VARIABLES = {200016, 200173}
SWITCH = {200264, 200127}
CONFLICT = {200009, 200010, 200182, 200183}
SELF = {20001: 200033, 20002: 200033, 20007: 200164}
NEGATE = {20001: 200003, 20002: 200003, 20007: 200176}
STRICT = {20001: {200007, 200008}, 20002: {200007, 200008}, 20007: {200180, 200181}}
SUPPORTED = set(range(200005, 200023)) | set(range(200178, 200192)) | set(range(200222, 200227)) | {200032, 200049, 200081, 200082, 200173} | MAPS | SWITCH


def _require(ok, message):
    if not ok:
        raise ValueError(message)


@lru_cache(maxsize=1)
def _profile():
    d = load('selectors')
    return (pairs(d['maps']), pairs(d['ops']), {int(k): set(v) for k, v in d['values'].items()})


@lru_cache(maxsize=None)
def _bindings(kind, d):
    _require(kind in KINDS and (d in SUPPORTED or d in (SELF[kind], NEGATE[kind])), 'unsupported client specialization')
    spec = g._definition(d, kind, 'beyond')
    c = g._compiler()
    if d in (SELF[kind], NEGATE[kind]):
        return (c._kind_mirror_declaration(kind, d)['kind'], {})
    source = c._kind_mirror()['byKey'][kind, d]
    options = c._node_ledger()['kindChoices']
    choices = {}
    for side, key in [(3, 'valueInputs'), (4, 'valueOutputs')]:
        for p in spec[key]:
            i = p['index']
            if not c._is_generic_port(g._port(d, kind, side, i)):
                continue
            pin = f'{side}:{i}'
            entries = options[kind, d, pin]
            if d in ENUM_MATCH:
                want = [v for v in entries if v['genericId'] == 210002]
            elif d in CONVERT and side == 3 and (i == 0):
                want = [v for v in entries if c._choice_enum_value(v) == 801]
            elif d in CONVERT and side == 4:
                want = [v for v in entries if (v['storageKind'], v['serverParamType']) == (4, 7)]
            else:
                want = [v for v in entries if (v['storageKind'], v['serverParamType']) in ((2, 3), (10002, 4), (10006, 24))]
                if d in VARIABLES | {200081, 200082}:
                    want = [v for v in want if v['storageKind'] == 2]
                if d in MAPS:
                    index = _profile()[0][kind, d]['bindings'][pin]
                    want = [v for v in want if v['choiceIndex'] == index]
            choices[side, i] = g._one(want, f'{d} {pin} Int32 profile')
    bindings = {f'{a}:{b}': v['choiceIndex'] for (a, b), v in choices.items()}
    matches = [v for v in source['variants'] if v['bindings'] == bindings]
    if d in MAPS:
        candidate = _profile()[0][kind, d]
        _require(candidate in matches, 'dictionary type disagrees with mirror table')
    else:
        candidate = g._one(matches, 'exact generic tuple')
    mirror = c._kind_mirror_tuple(candidate['kind'], kind)
    if (kind, d) in c.KIND_MIRROR_OPTIONAL_FIELD3:
        _require(d == 200005 and mirror[-1] == 10 and (bindings == {'3:0': 0, '3:1': 0}) and (_bindings(20002, d)[0][-1] == mirror[-1]), 'unresolved enum match')
    elif source['resolution'] == 'variant-choice':
        got = c._kind_mirror_declaration(kind, d, [v['choiceIndex'] for _, v in sorted(choices.items())])
        _require(got['kind'] == mirror and got['rule'] == 'variant-choice:exact', 'ambiguous kernel')
    else:
        _require(c._kind_mirror_declaration(kind, d)['kind'] == mirror, 'kernel mismatch')
    return (mirror, choices)


def _generic(choice, value=None):
    c = g._compiler()
    tag, storage = (choice['serverParamType'], choice['storageKind'])
    concrete = [_v(1, storage)]
    if value is not None:
        concrete.append(_v(2, 1))
    extra = []
    if (storage, tag) == (10006, 24):
        _require(value is None, 'client map must come from a bound node')
        pair = _m(102, _v(1, 3), _v(2, 3))
        extra.append(_m(5, _v(4, 1), _m(100, _m(1, _v(1, storage), pair))))
    concrete.append(_raw(4, c._kind_slot_bytes(tag)))
    if storage == 10002:
        _require(tag == 4, 'only integer lists supported')
        leaves = [_m(1, _v(1, 2), _v(2, 1), _raw(4, c._kind_slot_bytes(3)), _raw(102, c._graph_value_payload(102, number & (1 << 64) - 1))) for number in value or []]
        concrete.append(_m(109, *leaves))
    elif storage in (2, 4, 6):
        number = 0 if value is None else value
        if storage == 2:
            number &= (1 << 64) - 1
        concrete.append(_raw(100 + storage, c._graph_value_payload(100 + storage, number)))
    else:
        _require(storage == 10006, 'unhandled generic storage')
    prefix = [_v(1, choice['choiceIndex'])] if choice['choiceIndex'] else []
    return _m(3, _v(1, 10000), _v(2, 1), _m(110, *prefix, _m(2, *concrete), *extra))


def _generic_value(choice, raw):
    tag = choice['serverParamType']
    g._keys(raw, ('type', 'value'), ('group',) if tag == 13 else ())
    if tag == 3:
        _require(raw['type'] == 'int', 'expected int')
        return g._scalar('int', raw['value'])
    if tag == 13:
        group = g._integer(raw.get('group'), 'enum group', 1)
        value = g._scalar('enum', raw['value'])
        _require(raw['type'] == 'enum' and group + 10000 == choice['genericId'] and (value in _profile()[2][group]), 'wrong enum group or option')
        fixed = g._compiler()._choice_enum_value(choice)
        _require(fixed is None or value == fixed, 'wrong conversion operator')
        return value
    if tag == 4:
        values = raw['value']
        _require(raw['type'] == 'int-list' and isinstance(values, list) and (1 <= len(values) <= dv.LIMIT), 'expected 1..64 integers')
        return [g._scalar('int', v) for v in values]
    raise ValueError('requires a typed data edge')


def _pin(d, k, side, i, choice=None, value=None, link=None):
    c = g._compiler()
    sig = c._graph_pin_sig(side, i)
    kernel = g._input_signature(d, k, i) if side == 3 else sig
    tag = (choice or g._port(d, k, side, i))['serverParamType']
    if choice:
        decl = _generic(choice, value)
    elif link and d == NEGATE[k]:
        _require((side, i, tag) == (3, 0, 5), 'invalid negation input')
        decl = _m(3, _v(1, 6), _raw(4, c._kind_slot_bytes(5)), _m(106))
    elif link:
        decl = c._kind_type_declaration(tag)
    else:
        _require(d in CONFLICT and side == 3 and (i == 0) and (value == _profile()[1][k, d]), 'operator is not the resource declaration')
        decl = _m(3, _v(1, 6), _v(2, 1), _raw(4, c._kind_slot_bytes(13)), _raw(106, c._graph_value_payload(106, value)))
    conn = [_raw(5, c._graph_connection(link[0], 4, link[1]))] if link else []
    return _m(4, _raw(1, sig), _raw(2, kernel), decl, _v(4, tag), *conn)


def _literal(d, k, i, raw, choice):
    if choice is not None:
        value = _generic_value(choice, raw)
    elif d in CONFLICT and i == 0:
        g._keys(raw, ('declaredOperator',))
        value = g._scalar('enum', raw['declaredOperator'])
    else:
        return g._constant(d, k, i, raw)
    return (_pin(d, k, 3, i, choice, value), value)


def _check_collections(d, values):
    if d in LISTS | MAP_MAKERS:
        width = 2 if d in MAP_MAKERS else 1
        count = values[0]
        _require(count * width == len(values) - 1, 'invalid collection size')
        if d in MAP_MAKERS:
            _require(len({values[i] for i in range(1, len(values), 2)}) == count, 'duplicate map key')
    if d in MAP_FROM_LISTS:
        _require(len(set(values[0])) == len(values[0]) == len(values[1]), 'invalid key/value lists')
    if d in SWITCH:
        _require(len(set(values[1])) == len(values[1]), 'duplicate switch option')


def create(data, op):
    g._keys(op, ('op', 'typedClient', 'graphId', 'graphKind', 'name', 'nodes', 'edges'))
    c = g._compiler()
    name, kind = (g._scalar('string', op['name']), g._integer(op['graphKind'], 'graphKind'))
    _require(op['op'] == 'graph.create' and op['typedClient'] == VERSION and (kind in KINDS) and name.strip() and (g._mode(data) == 'beyond'), 'invalid typed client operation')
    gid = g._integer(op['graphId'], 'graphId', 1082130433, 1086324735)
    table, _, stable = g.ng.read_level_table(data)
    container = gc.decode_container(data)
    _require(stable and gid not in table.graph_ids and (gid != gc.parse_level(container.payload).level_id), 'unstable level or graph id already in use')
    nodes = op['nodes']
    _require(isinstance(nodes, list) and 1 <= len(nodes) <= 3000 and isinstance(op['edges'], list), 'invalid client graph size')
    typed, rows, wires, incoming, constants = ([], [], [], {}, {})
    for n, item in enumerate(nodes):
        g._keys(item, ('def',), ('x', 'y', 'inputs'))
        d = g._integer(item['def'], 'client node', 1)
        typed.append(_bindings(kind, d))
        rows.append({'definitionId': d, 'x': g._number(item.get('x', n % 8 * 400)), 'y': g._number(item.get('y', n // 8 * 500))})
    for e in op['edges']:
        g._keys(e, ('kind', 'from', 'to'))
        _require(e['kind'] == 'data' and all((isinstance(e[x], list) and len(e[x]) == 2 for x in ('from', 'to'))), 'expected a data edge')
        a, b = [g._integer(e[x][0], x, 1, len(nodes)) for x in ('from', 'to')]
        j, i = [g._integer(e[x][1], x) for x in ('from', 'to')]
        _require(a < b and (b, i) not in incoming, 'invalid driver')
        source = typed[a - 1][1].get((4, j)) or g._port(nodes[a - 1]['def'], kind, 4, j)
        target = typed[b - 1][1].get((3, i)) or g._port(nodes[b - 1]['def'], kind, 3, i)
        tag = source['serverParamType']
        _require(tag == target['serverParamType'] and (tag == 1 and nodes[a - 1]['def'] == SELF[kind] and (nodes[b - 1]['def'] in VARIABLES) or (tag == 5 and i == j == 0 and (nodes[a - 1]['def'] in STRICT[kind]) and (nodes[b - 1]['def'] == NEGATE[kind])) or (tag == 24 and nodes[a - 1]['def'] in MAP_FROM_LISTS | MAP_MAKERS and (nodes[b - 1]['def'] in MAPS - MAP_MAKERS - MAP_FROM_LISTS))), 'incompatible client data edge')
        incoming[b, i] = (a, j)
        wires.append({'from': a - 1, 'fromIndex': j, 'fromKind': 4, 'to': b - 1, 'toIndex': i, 'toKind': 3})
    plan = c._parse_nodegraph([{'graphKind': kind, 'graphId': gid, 'name': name, 'nodes': rows, 'edges': wires, 'values': []}])[0]
    plan.update(signalBindings={}, genericLinks={}, omittedInputs=[])
    fields = [_m(1, _v(1, 10000), _v(2, kind), _v(3, 21001), _v(5, gid)), g._text(2, name)]
    warnings = []
    authored = []
    for pos, item in enumerate(nodes, 1):
        d = item['def']
        spec = g._specs()[f'{d}:{kind}']
        mirror, choices = typed[pos - 1]
        inputs = item.get('inputs', {})
        _require(isinstance(inputs, dict), 'invalid inputs')
        keys = {g._index(ix) for ix in inputs}
        drivers = {ix for node, ix in incoming if pos == node}
        _require(not keys & drivers and keys | drivers == {p['index'] for p in spec['valueInputs']}, 'missing, extra or duplicate input')
        pins, local = ([], {})
        for i in sorted(keys | drivers):
            choice = choices.get((3, i))
            if i in drivers:
                pins.append(_pin(d, kind, 3, i, choice, link=incoming[pos, i]))
            else:
                literal, value = _literal(d, kind, i, inputs[str(i)], choice)
                constants[pos - 1, i] = local[i] = value
                pins.append(literal)
        _check_collections(d, local)
        for (side, i), choice in sorted(choices.items()):
            if side == 4:
                pins.append(_pin(d, kind, side, i, choice))
        if d in CONFLICT:
            warnings.append(f'{d} 名称与资源内运算符相反，仅按显式声明存档，不认定比较方向。')
        if d in MAPS:
            warnings.append(f'{d} 客户端字典的存储根据资源绑定推断，缺少回存实例。')
        if (kind, d) in c.KIND_MIRROR_OPTIONAL_FIELD3:
            warnings.append(f'{d} 已选定枚举组，未绑定的旧样本不能证明此镜像在编辑器生效。')
        coords = [gc.Field(num, gc.WIRE_32BIT, value=c._graph_float32_bits(rows[pos - 1][axis])) for num, axis in [(5, 'x'), (6, 'y')] if rows[pos - 1][axis]]
        fields.append(_m(3, _v(1, pos), _raw(2, c._graph_kind_record(d, kind)), _raw(3, c._kind_kind_record(mirror)), *pins, *coords, *c._kind_node_extra(d, kind)))
        authored.append(pins)
    fields.extend((gc.Field(i, w, value=v) for i, w, v in c.GRAPH_KIND_BODY_FIELDS[kind]))
    top = gc.parse_fields(container.payload)
    if not any((f.number == g.ng.NODEGRAPH_FIELD for f in top)):
        top.append(_m(g.ng.NODEGRAPH_FIELD))
        data = g.ng._rebuild(container, gc.encode_fields(sorted(top, key=lambda f: f.number)))
    result = c._insert_graph_record(data, _m(1, _m(1, *fields)))
    report = g._check_created(result, plan, constants)
    record = g._record(result, gid)
    for node, (mirror, choices), pins in zip(record.nodes, typed, authored):
        _require(node.second_kind_id == mirror[3], 'client kernel changed')
        actual = [p for p in node.fields if p.number == 4]
        _require(actual == pins, 'pin changed after serialization')
        by_slot = {g._pin_key(p): p.children() for p in actual}
        for slot, expected in choices.items():
            pin = by_slot[slot]
            choice = dv.msg(dv.msg(pin, 3), 110)
            inner = dv.msg(choice, 2)
            tag = c._client_slot_tag(dv.msg(inner, 4))
            _require(dv.num(choice, 1, 0) == expected['choiceIndex'] and dv.num(inner, 1) == expected['storageKind'] and (tag == expected['serverParamType'] == dv.num(pin, 4)), 'client generic type changed')
            if tag == 24:
                pair = dv.msg(dv.msg(dv.msg(choice, 5), 100), 1)
                _require([dv.num(dv.msg(pair, 102), j) for j in (1, 2)] == [3, 3], 'client map binding changed')
    report['clientBindings'] = VERSION
    report['warnings'] = warnings
    return (result, report)
