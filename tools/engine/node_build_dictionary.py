from __future__ import annotations
from contracts import load, pairs
from functools import lru_cache
import graph_ops as g
from graph_ops import _m, _v, _raw, dv, gc
MAP_DEFS = {948, 1088, 1158, 1298, 1368, 1438, 1508, 1578, 1648, 1718, 1788, 1928, 1938}
LIST_DEFS = {3, 100, 107, 114, 121, 128, 135, 142, 149, 151, 153, 160, 167, 509}
ALLOWED = MAP_DEFS | LIST_DEFS | {169, 179, 180, 209, 475}
VERSION = 'int-bindings-v1'


def require(test, why):
    if not test:
        raise ValueError(why)


@lru_cache(maxsize=1)
def _catalog():
    return (None, load('selectors')['groups'])


def _map_mirror(d):
    return load('selectors')['dicts'][str(d)]


def _variant(d, list_choice=0):
    require(d in ALLOWED, 'typedServer 仅支持已验证的服务端专门化')
    g._definition(d, 20000, 'beyond')
    c = g._compiler()
    table = c._kind_mirror()['byKey'][20000, d]
    if d == 179:
        require(table['resolution'] == 'static', '查询激活布设组的声明已变化')
        return (table['mirrorKind'][-1], {})
    if d in MAP_DEFS:
        mirror = _map_mirror(d)
        variant = g._one([v for v in table['variants'] if v['kind'][-1] == mirror], 'dictionary')
    elif d in LIST_DEFS:
        slot = '3:1' if d == 3 else '3:0'
        integer_list = g._one([v for v in c._node_ledger()['choices'][d, slot] if (v['storageKind'], v['serverParamType']) == (10002, 8)], 'int list')
        variant = g._one([v for v in table['variants'] if v['bindings'][slot] == integer_list['choiceIndex']], 'integer-list kernel')
    else:
        option = {169: list_choice, 180: 1, 209: 0, 475: 2}[d]
        keys = {169: '3:1', 180: '3:1', 209: '3:2', 475: '3:0'}
        variant = g._one([v for v in table['variants'] if v['bindings'][keys[d]] == option], 'generic')
    require(variant['kind'][:3] == [10001, 20000, 22000], '非服务端原生节点')
    choices = c._node_ledger()['choices']
    ports = {}
    for pin, ix in variant['bindings'].items():
        slot = tuple(map(int, pin.split(':')))
        ports[slot] = g._one([e for e in choices[d, pin] if e['choiceIndex'] == ix], 'generic pin')
    return (variant['kind'][-1], ports)


def _edge(a, b, i):
    return {'kind': 'data', 'from': [a, 0], 'to': [b, i]}


def _declaration(choice, key=3, value=3):
    if choice['serverParamType'] != 27:
        return g._compiler()._graph_type_declaration(choice)
    require(choice['storageKind'] == 10006 and choice['choiceIndex'] == 0, '字典选择器已变化')
    descriptor = _m(4, _v(1, 1), _m(100, _v(1, 27), _v(2, 2), _m(101, _v(1, key), _v(2, value))))
    concrete = _m(2, _v(1, 10003), descriptor, _m(112))
    nested = _m(5, _v(4, 1), _m(100, _m(1, _v(1, 10003), _m(102, _v(1, key), _v(2, value)))))
    return _m(3, _v(1, 10000), _v(2, 1), _m(110, concrete, nested))


def _input(d, i, raw, choice):
    if choice is None:
        return g._constant(d, 20000, i, raw)
    c = g._compiler()
    tag = choice['serverParamType']
    if tag == 3:
        g._keys(raw, ('type', 'value'))
        require(raw['type'] == 'int', '需要整型常量')
        expected = g._scalar('int', raw['value'])
        encoded = expected & (1 << 64) - 1
    elif tag == 20:
        g._keys(raw, ('type', 'value'))
        require(raw['type'] == 'config-id', '需要铭牌配置 ID')
        expected = encoded = g._integer(raw['value'], '铭牌配置 ID', 1)
    elif tag == 14:
        g._keys(raw, ('type', 'group', 'value'))
        expected = encoded = g._scalar('enum', raw['value'])
        group = g._integer(raw['group'], 'enum group', 1)
        options = _catalog()[1][str(choice['genericId'] - 10000)]['options']
        require(raw['type'] == 'enum' and group + 10000 == choice['genericId'] and (expected in {x['value'] for x in options}), '枚举组或枚举值不匹配')
        fixed = c._choice_enum_value(choice)
        require(fixed is None or fixed == expected, '运算符与节点定义不匹配')
    else:
        raise ValueError('此类型必须由上游节点生成')
    value = c._graph_form_a_record(choice, tag, c.GRAPH_VALUE_STORAGE[tag][1], encoded)
    sig = c._graph_pin_sig(3, i)
    return (_m(4, _raw(1, sig), _raw(2, sig), _raw(3, value), _v(4, tag)), expected)


def _declaration_pin(side, i, choice, link=None):
    c = g._compiler()
    sig = c._graph_pin_sig(side, i)
    fields = [_raw(1, sig), _raw(2, sig), _declaration(choice), _v(4, choice['serverParamType'])]
    if link:
        fields.append(_raw(5, c._graph_connection(link[0], 4, link[1])))
    return _m(4, *fields)


def _verify_choices(record, expected):
    for node, (mirror, choices) in zip(record.nodes, expected):
        require(node.second_kind_id == mirror, '具体类型镜像不一致')
        pins = {g._pin_key(f): f.children() for f in node.fields if f.number == 4}
        for slot, choice in choices.items():
            pin = pins[slot]
            decl = dv.msg(dv.msg(pin, 3), 110)
            value = dv.msg(decl, 2)
            tag = choice['serverParamType']
            require(dv.num(decl, 1, 0) == choice['choiceIndex'] and dv.num(pin, 4) == tag, '泛型选择或服务端类型不一致')
            desc = dv.descriptor(value)
            require(desc['serverType'] == tag, '具体类型不匹配')
            if tag == 27:
                require(desc['keyServerType'] == desc['valueServerType'] == 3 and desc['implementation'] == 2 and (not dv.read_dictionary(value)['pairs']), '整型字典声明校验失败')
                nested = dv.msg(dv.msg(dv.msg(decl, 5), 100), 1)
                pair = dv.msg(nested, 102)
                require(dv.num(nested, 1) == 10003 and dv.num(pair, 1) == dv.num(pair, 2) == 3, '嵌套字典类型不一致')
            else:
                require(dv.num(value, 1, 0) == choice['storageKind'], '存储类型不匹配')


def nameplate_graph(graph_id, name, config_ids, host_def=71):
    require(host_def == 71 and isinstance(config_ids, list) and (1 <= len(config_ids) <= 100), '铭牌示例只支持实体创建事件和 1–100 个配置 ID')
    values = {'0': len(config_ids)}
    for i, value in enumerate(config_ids, 1):
        values[str(i)] = {'type': 'config-id', 'value': g._integer(value, '铭牌配置 ID', 1)}
    return {'op': 'graph.create', 'graphId': graph_id, 'graphKind': 20000, 'name': name, 'typedServer': 'nameplates-v1', 'nodes': [{'def': host_def}, {'def': 169, 'inputs': values}, {'def': 617}], 'edges': [{'kind': 'exec', 'from': [1, 0], 'to': [3, 0]}, _edge(1, 3, 0), _edge(2, 3, 1)]}


def _nameplate(data, op):
    nodes = op['nodes']
    require(isinstance(nodes, list) and len(nodes) == 3 and isinstance(nodes[1], dict), '铭牌图需要创建事件、配置列表和生效铭牌')
    inputs = nodes[1].get('inputs', {})
    require(isinstance(inputs, dict), '铭牌配置列表格式错误')
    count = g._integer(inputs.get('0'), '数量', 1, 100)
    require(all((isinstance(inputs.get(str(i)), dict) for i in range(1, count + 1))), '缺少铭牌配置')
    ids = [inputs[str(i)].get('value') for i in range(1, count + 1)]
    require(op == nameplate_graph(op['graphId'], op['name'], ids), '铭牌配置、数量或连线不一致')
    require(len(set(ids)) == count, '铭牌列表不应使用重复 ID')
    c = g._compiler()
    for f, direction, pin in ((71, 2, 0), (617, 1, 0), (71, 4, 0), (617, 3, 0), (617, 3, 1)):
        g._port(f, 20000, direction, pin)
    require(g._port(617, 20000, 3, 1)['serverParamType'] == 22, '铭牌配置列表类型发生变化')
    mirror, choices = _variant(169, list_choice=7)
    require(choices[4, 0]['serverParamType'] == 22, '上游必须是配置 ID 列表')

    def edge_pin(side, ix, tag, src, direction):
        sig = c._graph_pin_sig(side, ix)
        fields = [_raw(1, sig), _raw(2, sig)]
        if tag:
            fields.append(_v(4, tag))
        fields.append(_raw(5, c._graph_connection(src, direction, 0)))
        return _m(4, *fields)

    def node(pos, d, mirror_id, pins):
        fields = [_v(1, pos), _raw(2, c._graph_kind_record(d)), _raw(3, c._graph_kind_record(mirror_id)), *pins]
        fields.append(gc.Field(5, gc.WIRE_32BIT, value=c._graph_float32_bits(340 * pos)))
        return _m(3, *fields)
    constants = {}
    pins = []
    for i in range(101):
        if i > count:
            pins.append(_declaration_pin(3, i, choices[3, i]))
        else:
            pin, expected = _input(169, i, inputs[str(i)], choices.get((3, i)))
            pins.append(pin)
            constants[1, i] = expected
    pins.append(_declaration_pin(4, 0, choices[4, 0]))
    fields = [node(1, 71, 71, [edge_pin(2, 0, None, 3, 1)]), node(2, 169, mirror, pins), node(3, 617, 617, [edge_pin(3, 0, 1, 1, 4), edge_pin(3, 1, 22, 2, 4)])]
    header = _m(1, _v(1, 10000), _v(2, 20000), _v(3, 21001), _v(5, op['graphId']))
    entry = _m(1, _m(1, header, g._text(2, op['name']), *fields))
    result = c._insert_graph_record(data, entry)
    plan = {'graphId': op['graphId'], 'graphKind': 20000, 'name': op['name'], 'signalBindings': {}, 'genericLinks': {}, 'omittedInputs': [], 'nodes': [{'definitionId': n['def'], 'x': 340 * i, 'y': 0} for i, n in enumerate(nodes, 1)], 'edges': [{'from': e['from'][0] - 1, 'fromIndex': 0, 'to': 2, 'toIndex': e['to'][1], 'fromKind': 2 if e['kind'] == 'exec' else 4, 'toKind': 1 if e['kind'] == 'exec' else 3} for e in op['edges']]}
    report = g._check_created(result, plan, constants)
    _verify_choices(g._record(result, op['graphId']), [(71, {}), (mirror, choices), (617, {})])
    return (result, report)


def create(data, op):
    if 'entry-v1' in (op.get('typedServer'), op.get('typedClient')):
        import node_build_entry as module
        return module.create(data, op)
    if op.get('typedServer') in ('float-struct-v1', 'message-queue-v1') or op.get('typedClient') == 'float-struct-v1':
        import node_build_struct as module
        return module.create(data, op)
    g._keys(op, ('op', 'graphKind', 'graphId', 'name', 'nodes', 'edges', 'typedServer'))
    require(op['typedServer'] in (VERSION, 'nameplates-v1') and op['op'] == 'graph.create' and (op['graphKind'] == 20000) and (g._mode(data) == 'beyond'), '仅支持超限服务端 int-bindings-v1')
    graph_id = g._integer(op['graphId'], 'graphId', 1073741825, 1077936127)
    table, _, exact = g.ng.read_level_table(data)
    container = gc.decode_container(data)
    require(exact and graph_id not in table.graph_ids and (graph_id != gc.parse_level(container.payload).level_id), '图编号冲突或原图不可无损读取')
    name = op['name']
    require(isinstance(name, str) and name.strip() and ('\x00' not in name), '图名无效')
    if op['typedServer'] == 'nameplates-v1':
        return _nameplate(data, op)
    nodes = op['nodes']
    require(isinstance(nodes, list) and 1 <= len(nodes) <= 3000 and isinstance(op['edges'], list), '节点或连线列表无效')
    c = g._compiler()
    plan = {'graphId': graph_id, 'graphKind': 20000, 'name': name, 'nodes': [], 'edges': [], 'signalBindings': {}, 'omittedInputs': [], 'genericLinks': {}}
    constants, bindings, incoming, fields = ({}, [], {}, [])
    for pos, node in enumerate(nodes):
        g._keys(node, ('def',), ('x', 'y', 'inputs'))
        d = g._integer(node['def'], 'definitionId', 1)
        bindings.append(_variant(d))
        plan['nodes'].append({'definitionId': d, 'x': g._number(node.get('x', 360 * pos)), 'y': g._number(node.get('y', 0))})
    for edge in op['edges']:
        g._keys(edge, ('kind', 'from', 'to'))
        require(edge['kind'] == 'data', '此专门化只接数据线')
        require(all((isinstance(edge[k], list) and len(edge[k]) == 2 for k in ('from', 'to'))), '端点格式错误')
        a, b = [g._integer(edge[k][0], k, 1, len(nodes)) for k in ('from', 'to')]
        j, i = [g._integer(edge[k][1], k) for k in ('from', 'to')]
        require(a < b and (b, i) not in incoming, '只支持无环、单输入源图')
        source = bindings[a - 1][1].get((4, j)) or g._port(nodes[a - 1]['def'], 20000, 4, j)
        target = bindings[b - 1][1].get((3, i))
        require(target and source['serverParamType'] in (8, 27) and (source['serverParamType'] == target['serverParamType']) and (source['storageKind'] == target['storageKind']), '连接需匹配的整型列表或整型字典')
        incoming[b, i] = (a, j)
        plan['edges'].append({'from': a - 1, 'fromIndex': j, 'fromKind': 4, 'to': b - 1, 'toIndex': i, 'toKind': 3})
    header = _m(1, _v(1, 10000), _v(2, 20000), _v(3, 21001), _v(5, graph_id))
    fields.extend([header, g._text(2, name)])
    for pos, node in enumerate(nodes, 1):
        d = node['def']
        mirror, choices = bindings[pos - 1]
        spec = g._specs()[f'{d}:20000']
        pins = []
        values = node.get('inputs', {})
        require(isinstance(values, dict), '端口键必须为字符串序号')
        literal_indices = {g._index(ix) for ix in values}
        edge_indices = {ix for p, ix in incoming if p == pos}
        ports = spec['valueInputs']
        dormant = []
        if d == 169:
            count = g._integer(values.get('0'), '列表长度', 1, len(ports) - 1)
            ports, dormant = (ports[:count + 1], ports[count + 1:])
        require(not literal_indices & edge_indices and literal_indices | edge_indices == {p['index'] for p in ports}, '缺少输入或输入冲突')
        for i in sorted(literal_indices | edge_indices):
            choice = choices.get((3, i))
            if i in edge_indices:
                pins.append(_declaration_pin(3, i, choice, incoming[pos, i]))
            else:
                pin, expected = _input(d, i, values[str(i)], choice)
                constants[pos - 1, i] = expected
                pins.append(pin)
        for pin in dormant:
            pins.append(_declaration_pin(3, pin['index'], choices[3, pin['index']]))
        if d in (169, 1788):
            count = (len(ports) - 1) // (2 if d == 1788 else 1)
            require(constants.get((pos - 1, 0)) == count, '动态数量与使用端口数不匹配')
            if d == 1788:
                require(len({constants[pos - 1, 2 * i + 1] for i in range(count)}) == count, '重复字典键')
        for (side, ix), choice in sorted(choices.items()):
            if side == 4:
                pins.append(_declaration_pin(4, ix, choice))
        coords = [gc.Field(n, gc.WIRE_32BIT, value=c._graph_float32_bits(plan['nodes'][pos - 1][k])) for n, k in ((5, 'x'), (6, 'y')) if plan['nodes'][pos - 1][k]]
        fields.append(_m(3, _v(1, pos), _raw(2, c._graph_kind_record(d)), _raw(3, c._graph_kind_record(mirror)), *pins, *coords))
    top = gc.parse_fields(container.payload)
    if not any((f.number == g.ng.NODEGRAPH_FIELD for f in top)):
        top.append(_m(g.ng.NODEGRAPH_FIELD))
        data = g.ng._rebuild(container, gc.encode_fields(sorted(top, key=lambda f: f.number)))
    result = c._insert_graph_record(data, _m(1, _m(1, *fields)))
    report = g._check_created(result, plan, constants)
    _verify_choices(g._record(result, graph_id), bindings)
    return (result, report)
