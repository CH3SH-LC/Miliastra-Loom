from __future__ import annotations
import graph_ops as g
from graph_ops import _m, _v, _raw, _text, dv, gc
FAMILIES = {20000: (300002, 300003, 300004), 20001: (200160, 200161), 20002: (200160, 200161), 20007: (200236, 200237)}
ROLES = {d: ix for family in FAMILIES.values() for ix, d in enumerate(family)}
START = 1610612740


def require(ok, text):
    if not ok:
        raise ValueError(text)


def template():
    return {'id': 1077936130, 'name': '大剑装备属性', 'fields': [{'name': '攻击力加成', 'default': 10.0}, {'name': '防御力加成', 'default': 10.0}, {'name': '生命值加成', 'default': 100.0}]}


def _type(typ):
    g._keys(typ, ('id', 'name', 'fields'))
    g._integer(typ['id'], 'struct id', 1077936129, 1082130431)
    fields = typ['fields']
    require(isinstance(fields, list) and len(fields) == 3, '专门化只支持三个浮点字段')
    for field in fields:
        g._keys(field, ('name', 'default'))
        g._number(field['default'])
    names = [typ['name']] + [f['name'] for f in fields]
    require(all((g._scalar('string', s).strip() and len(s) <= 40 for s in names)) and len(set(names)) == 4, '结构体名称与字段必须非空、互不重复')


def ports_for(d, op):
    typ = op['structure']
    ports = [] if ROLES[d] == 0 else [{'index': 0, 'name': typ['name'], 'type': 'struct'}]
    if ROLES[d] != 1:
        for field in typ['fields']:
            ports.append({'index': len(ports), 'name': field['name'], 'type': 'float'})
            if d == 300004:
                ports.append({'index': len(ports), 'name': '是否设置_' + field['name'], 'type': 'bool'})
    return ports


def _float(n, val):
    return gc.Field(n, gc.WIRE_32BIT, value=g._compiler()._graph_float32_bits(g._number(val)))


def _directory(typ):
    fields = [_v(1, typ['id'])]
    for i, field in enumerate(typ['fields'], 1):
        defn = _m(1, _v(1, 5), _m(2))
        value = _m(3, _v(1, 5), _m(2, _v(1, 5), _m(2)), _m(15, _float(1, field['default'])))
        fields.append(_m(3, defn, value, _text(5, field['name']), _text(501, field['name']), _v(502, 5), _v(503, i)))
    fields.extend([_text(501, typ['name']), _v(502, 1), _v(503, 11)])
    return _m(6, _m(1, *fields), _m(2, *fields), _v(3, 11), _v(4, 3))


def _reference(n, role, kind):
    return _m(n, _v(1, 10001), _v(2, kind), _v(3, 22001), _v(5, START + role))


def _definition(typ, role, kind=20000):
    header = _m(4, _reference(1, role, kind), _reference(2, role, kind), _m(4))
    float_tag, struct_tag = (5, 25) if kind == 20000 else (7, 22)
    ports = []
    next_pin = (18, 22, 26)[role]

    def add(direction, index, name, payload, marker=None):
        nonlocal next_pin
        parts = [_text(1, name)] if name else []
        parts += [_v(2, 1), _raw(3, g._compiler()._graph_pin_sig(direction, index)), payload]
        if marker:
            parts.append(_m(5, _v(1, marker)))
        ports.append(_m(99 + direction, *parts, _v(8, next_pin)))
        next_pin += 1

    def scalar():
        return _m(4, _v(1, 4), _v(3, float_tag), _v(4, float_tag))
    struct = _m(4, _v(1, 10001), _v(3, struct_tag), _v(4, struct_tag), _m(104, _v(2, typ['id'])))
    if role == 2:
        add(1, 0, '', _m(4))
        add(2, 0, '', _m(4))
    if role:
        add(3, 0, typ['name'], struct, 13)
    if role == 2:
        ports.append(_m(102, _text(1, '修改对象'), _m(4), _m(5, _v(1, 16)), _v(8, 3)))
        next_pin += 1
    for ix, field in enumerate(typ['fields']):
        if role == 2:
            add(3, ix * 2 + 1, field['name'], scalar(), 15)
            add(3, ix * 2 + 2, '是否设置_' + field['name'], _m(4, _v(1, 6), _v(4, 4), _m(101, _v(1, 1))), 14)
        else:
            add(3 + role, ix, field['name'], scalar())
    if role == 0:
        add(4, 0, typ['name'], struct, 13)
    dynamic = _m(107, _v(1, 1003 + role), _m(104 + role, _v(1, typ['id'])))
    title = g._specs()[f'{FAMILIES[kind][role]}:{kind}']['name']
    category = [_v(204, 3 if role == 2 else 4)] if kind == 20000 else []
    return _m(2, _m(1, header, *ports, dynamic, _text(200, title), _v(203, 1 if role == 2 else 5), *category))


def _register(data, typ, kind=20000):
    container = gc.decode_container(data)
    top = gc.parse_fields(container.payload)
    ti = g.ng._table_index(top)
    table = top[ti].children()
    require(not any((f.number in (2, 6) for f in table)), '不覆盖已有的动态节点目录或结构体')
    table += [_definition(typ, role, kind) for role in range(len(FAMILIES[kind]))] + [_directory(typ)]
    top[ti] = _m(10, *sorted(table, key=lambda f: f.number))
    tab = dv.one(top, 6, 2)
    groups = tab.children()
    target = g._one([f for f in groups if f.number == 1 and dv.num(f.children(), 1, 0) == 29], '结构体目录')
    entries = target.children()
    folder = dv.one(entries, 3, 2)
    require(not any((f.number == 5 for f in folder.children())), '仅支持空结构体目录')
    ref = _m(5, _v(1, 4100), _v(2, typ['id']))
    entries[entries.index(folder)] = _m(3, *folder.children(), ref)
    groups[groups.index(target)] = _m(1, *entries)
    top[top.index(tab)] = _m(6, *groups)
    return g.ng._rebuild(container, gc.encode_fields(top))


def _struct_binding(typ):
    _type(typ)
    schema = _m(100, _v(1, typ['id']))
    server = _m(100, _v(1, 25), _v(2, 1), schema)
    value = _m(2, _v(1, 10001), _m(4, _v(1, 1), server), _m(108))
    meta = _m(5, _v(4, 1), _m(100, _m(1, _v(1, 10001), schema)))
    return _m(3, _v(1, 10000), _v(2, 1), _m(110, value, meta))


def _inputs(node, op):
    role = ROLES[node['def']]
    values = node.get('inputs', {})
    ports = ports_for(node['def'], op)
    require(isinstance(values, dict) and set(values) == {str(p['index']) for p in ports if p['type'] != 'struct'}, '必须逐项指定结构体成员值')
    result = []
    for p in ports:
        ix = p['index']
        tags = {'struct': 25, 'bool': 4, 'float': 5} if op['graphKind'] == 20000 else {'struct': 22, 'float': 7}
        tag = tags[p['type']]
        uid = (18, 22, 28)[role] + ix + int(role == 2 and ix > 0)
        raw = values.get(str(ix))
        result.append((ix, uid, tag, None if p['type'] == 'struct' else g._scalar(p['type'], raw)))
    return result


def _instance(pos, node, op):
    role = ROLES[node['def']]
    kind = op['graphKind']
    c = g._compiler()
    fields = [_v(1, pos), _reference(2, role, kind), _reference(3, role, kind)]
    for ix, uid, tag, raw in _inputs(node, op):
        signature = c._graph_pin_sig(3, ix)
        parts = [_raw(1, signature), _raw(2, signature)]
        if raw is None:
            if kind != 20000:
                parts.append(c._kind_type_declaration(tag))
            parts += [_v(4, tag), _raw(5, c._graph_connection(1, 4, 0))]
        elif kind != 20000:
            parts += [_m(3, _v(1, 4), _v(2, 1), _raw(4, c._kind_slot_bytes(tag)), _raw(104, c._graph_value_payload(104, raw))), _v(4, tag)]
        else:
            parts += [_raw(3, c._graph_param_record({'serverParamType': tag, 'value': raw})), _v(4, tag)]
        fields.append(_m(4, *parts, _v(7, uid)))
    return _m(3, *fields, _float(5, pos * 400))


def _verify_directory(data, op):
    typ, nodes = (op['structure'], op['nodes'])
    kind = op['graphKind']
    table = g._table(data)
    require(dv.one(table, 6, 2) == _directory(typ), '目录与镜像不一致')
    definitions = [f for f in table if f.number == 2]
    require(definitions == [_definition(typ, i, kind) for i in range(len(FAMILIES[kind]))], '结构体节点定义不一致')
    tabs = dv.msg(gc.parse_fields(gc.decode_container(data).payload), 6)
    group = g._one([f.children() for f in tabs if f.number == 1 and dv.num(f.children(), 1, 0) == 29], '结构体页签')
    entry = dv.msg(dv.msg(group, 3), 5)
    require((dv.num(entry, 1), dv.num(entry, 2)) == (4100, typ['id']), '结构体页签不一致')
    record = g._record(data, op['graphId'])
    require(record.header[2] == kind and record.name == op['name'] and (len(record.nodes) == len(nodes)), '结构体图头或节点数错误')
    return record


def _verify_instances(nodes, actual_nodes, op, start=1):
    kind = op['graphKind']
    require(len(nodes) == len(actual_nodes), '动态节点实例数量不一致')
    actual = []
    for pos, (spec, n) in enumerate(zip(nodes, actual_nodes), start):
        role = ROLES[spec['def']]
        uid = START + role
        require((n.index, n.definition_id, n.second_kind_id) == (pos, uid, uid), '结构体实例绑定错误')
        for slot in (2, 3):
            ref = dv.msg(n.fields, slot)
            require([dv.num(ref, j) for j in (1, 2, 3, 5)] == [10001, kind, 22001, uid], '动态节点的图种或定义编号不一致')
        actual.append(uid)
        pins = [f for f in n.fields if f.number == 4]
        expected = _inputs(spec, op)
        require(len(pins) == len(expected), '结构体缺少输入')
        read = {v.port_index: v.value for v in g.edges.parse_values(n)}
        for pin, (ix, pin_id, tag, val) in zip(pins, expected):
            f = pin.children()
            require(g._pin_key(pin) == (3, ix) and dv.num(f, 7) == pin_id and (dv.num(f, 4) == tag), '动态端口 ID 或类型不匹配')
            if kind != 20000:
                fields = dv.msg(f, 3)
                require(g._compiler()._client_slot_tag(dv.msg(fields, 4)) == tag, '客户端类型不同')
                if val is not None:
                    bits = next((x.value for x in dv.msg(fields, 104) if x.number == 1), 0)
                    require(dv.num(fields, 1) == 4 and bits == g._compiler()._graph_float32_bits(val or 0.0), '客户端浮点字段值不同')
            elif val is not None:
                require(read[ix] == val and g.edges._slot_server_type(dv.msg(f, 3)) == tag, '字段值读回不一致')
    return actual


def _connections(record):
    edges = [e for n in record.nodes for e in g.edges.parse_connections(n)]
    require(all((e.signature_mirrored for e in edges)), '端口镜像签名不一致')
    return sorted(((e.source_node, e.source_kind, e.source_index, e.target_node, e.target_kind, e.target_index) for e in edges))


def verify(data, op):
    record = _verify_directory(data, op)
    nodes = op['nodes']
    if op.get('typedServer') == 'message-queue-v1':
        return _verify_queue(record, op)
    require(_connections(record) == ([(1, 4, 0, 2, 3, 0)] if len(nodes) > 1 else []), '结构体数据线不一致')
    return _verify_instances(nodes, record.nodes, op)


def notification_graph(graph_id, name, queue_index, item_index, values):
    require(isinstance(values, list) and len(values) == 3, '消息队列模板需要三项浮点数据')
    typ = template()
    typ['name'] = '装备属性'
    vals = {str(i): g._number(x) for i, x in enumerate(values)}
    return {'op': 'graph.create', 'graphId': g._integer(graph_id, 'graphId', 1073741825, 1077936127), 'graphKind': 20000, 'name': name, 'typedServer': 'message-queue-v1', 'structure': typ, 'nodes': [{'def': 826}, {'def': 300002, 'inputs': vals}, {'def': 833, 'inputs': {'1': g._integer(queue_index, '消息队列索引', 0, 2 ** 31 - 1), '2': g._integer(item_index, '消息项序号', 0, 2 ** 31 - 1)}}], 'edges': [{'kind': 'exec', 'from': [1, 0], 'to': [3, 0]}, {'kind': 'data', 'from': [1, 0], 'to': [3, 0]}, {'kind': 'data', 'from': [2, 0], 'to': [3, 3]}]}


def _verify_queue(record, op):
    entry, packed, target = record.nodes
    require((entry.index, entry.definition_id, entry.second_kind_id) == (1, 826, 826), '错误的玩家事件')
    ids = _verify_instances(op['nodes'][1:2], [packed], op, 2)
    require((target.index, target.definition_id, target.second_kind_id) == (3, 833, None) and (not any((f.number == 3 for f in target.fields))), '不应伪造消息队列的静态镜像')
    require(_connections(record) == [(1, 2, 0, 3, 1, 0), (1, 4, 0, 3, 3, 0), (2, 4, 0, 3, 3, 3)], '消息队列连线不匹配')
    pins = [f for f in target.fields if f.number == 4]
    require([g._pin_key(p) for p in pins] == [(3, i) for i in range(4)] and [dv.num(p.children(), 4) for p in pins] == [1, 3, 3, 25], '消息队列输入类型不一致')
    for i in (1, 2):
        require(g._read_constant(target, 20000, i) == op['nodes'][-1]['inputs'][str(i)], '队列索引或序号不一致')
    holder = dv.msg(pins[-1].children(), 3)
    choice = dv.msg(holder, 110)
    value = dv.msg(choice, 2)
    server = dv.msg(dv.msg(value, 4), 100)
    metadata = dv.msg(dv.msg(dv.msg(choice, 5), 100), 1)
    require(dv.num(holder, 1) == 10000 and dv.num(choice, 1, 0) == 0 and (dv.num(value, 1) == dv.num(metadata, 1) == 10001) and (dv.num(server, 1) == 25) and (dv.num(server, 2) == 1) and (dv.num(dv.msg(server, 100), 1) == dv.num(dv.msg(metadata, 100), 1) == op['structure']['id']), '结构体泛型槽没有绑定到同一结构体')
    return [826, *ids, 833]


def _queue_entry(op):
    nodes = op['nodes']
    require(isinstance(nodes, list) and len(nodes) == 3 and all((isinstance(n, dict) for n in nodes)), '消息队列必须包含事件、拼装和调用三节点')
    values, inputs = [n.get('inputs') for n in nodes[1:]]
    require(isinstance(values, dict) and isinstance(inputs, dict), '缺少消息数据、队列索引或序号')
    expected = notification_graph(op['graphId'], op['name'], inputs.get('1'), inputs.get('2'), [values.get(str(i)) for i in range(3)])
    expected['structure'] = op['structure']
    require(expected == op, '消息队列的节点、参数或接线不匹配')
    c = g._compiler()
    for d, side, ix in ((826, 2, 0), (833, 1, 0), (826, 4, 0), (833, 3, 0), (833, 3, 3)):
        port = g._port(d, 20000, side, ix)
        if side in (3, 4) and ix == 0:
            require((port['storageKind'], port['serverParamType']) == (0, 1), '必须使用玩家实体引用')
    typed = g._one(c._node_ledger()['choices'][833, '3:3'], '消息数据结构体')
    require((typed['choiceIndex'], typed['storageKind'], typed['serverParamType']) == (0, 10004, 25), '消息队列泛型条件已变更')
    mirrors = c._kind_mirror()['byKey']
    require(mirrors[20000, 826]['mirrorKind'][-1] == 826 and mirrors[20000, 833]['resolution'] == 'none', '资源中的事件或消息队列镜像已变化')

    def connected(side, ix, peer, other, tag=None, declaration=None):
        sig = c._graph_pin_sig(side, ix)
        args = [_raw(1, sig), _raw(2, sig)]
        if declaration:
            args.append(declaration)
        if tag:
            args.append(_v(4, tag))
        return _m(4, *args, _raw(5, c._graph_connection(peer, other, 0)))
    event = _m(3, _v(1, 1), _raw(2, c._graph_kind_record(826)), _raw(3, c._graph_kind_record(826)), connected(2, 0, 3, 1), _float(5, 400))
    pack = _instance(2, nodes[1], op)
    target = _m(3, _v(1, 3), _raw(2, c._graph_kind_record(833)), connected(3, 0, 1, 4, 1), *[g._constant(833, 20000, i, inputs[str(i)])[0] for i in (1, 2)], connected(3, 3, 2, 4, 25, _struct_binding(op['structure'])), _float(5, 1200))
    header = _m(1, _v(1, 10000), _v(2, 20000), _v(3, 21001), _v(5, op['graphId']))
    return _m(1, _m(1, header, _text(2, op['name']), event, pack, target))


def create(data, op):
    kind = g._integer(op.get('graphKind'), 'graphKind')
    selector = 'typedServer' if kind == 20000 else 'typedClient'
    g._keys(op, ('op', selector, 'structure', 'graphId', 'graphKind', 'name', 'nodes', 'edges'))
    queue = kind == 20000 and op[selector] == 'message-queue-v1'
    require(g._mode(data) == 'beyond' and kind in FAMILIES and (queue or op[selector] == 'float-struct-v1') and (op['op'] == 'graph.create'), '只接受超限结构体图')
    typ, nodes = (op['structure'], op['nodes'])
    _type(typ)
    limits = (1073741825, 1077936127) if kind == 20000 else (1082130433, 1086324735)
    graph_id = g._integer(op['graphId'], 'graphId', *limits)
    table, _, stable = g.ng.read_level_table(data)
    require(stable and graph_id not in table.graph_ids and (graph_id != gc.parse_level(gc.decode_container(data).payload).level_id), '图编号冲突或图不可无损读取')
    require(not any((n.definition_id in range(START, START + 3) for r in table.records for n in r.nodes)), '动态类型编号已有实例')
    require(g._scalar('string', op['name']).strip(), '图名称无效')
    if queue:
        entry = _queue_entry(op)
        result = g._compiler()._insert_graph_record(_register(data, typ), entry)
        ids = verify(result, op)
        return (result, {'graphId': graph_id, 'graphKind': kind, 'nodes': 3, 'edges': 3, 'constants': 5, 'structType': typ['id'], 'dynamicDefinitionIds': ids[1:2], 'runtimeVerified': False, 'kernelBinding': 'pending-editor', 'warnings': ['833 消息队列仅完成结构写入和读回。资源只给出动态选择器 66002，静态镜像待编辑器绑定。', '需要悬浮交互页操作事件、消息队列控件及采用同一结构体的消息项模板。']})
    require(isinstance(nodes, list) and len(nodes) in (1, 2), '图节点数量无效')
    for node in nodes:
        g._keys(node, ('def',), ('inputs',))
    family = FAMILIES[kind]
    require([n['def'] for n in nodes] in [[family[0]]] + [[family[0], d] for d in family[1:]], '结构体类型链不匹配')
    if kind != 20000:
        require(g._port(family[0], kind, 4, 0)['serverParamType'] == 22 == g._port(family[1], kind, 3, 0)['serverParamType'], '客户端结构体描述符已变更')
    require(op['edges'] == ([{'kind': 'data', 'from': [1, 0], 'to': [2, 0]}] if len(nodes) > 1 else []), '需要首节点输出的同一结构体')
    header = _m(1, _v(1, 10000), _v(2, kind), _v(3, 21001), _v(5, graph_id))
    extra = [gc.Field(i, w, value=v) for i, w, v in g._compiler().GRAPH_KIND_BODY_FIELDS.get(kind, ())]
    entry = _m(1, _m(1, header, _text(2, op['name']), *[_instance(i, n, op) for i, n in enumerate(nodes, 1)], *extra))
    result = g._compiler()._insert_graph_record(_register(data, typ, kind), entry)
    ids = verify(result, op)
    return (result, {'graphId': graph_id, 'graphKind': kind, 'nodes': len(nodes), 'edges': len(op['edges']), 'constants': sum((len(n.get('inputs', {})) for n in nodes)), 'structType': typ['id'], 'dynamicDefinitionIds': ids, 'runtimeVerified': False})
