from __future__ import annotations
from copy import copy, deepcopy
import graph_ops as g
from graph_ops import _m, _v, _raw, dv, gc
VERSION = 'entry-v1'
START = {20000: 71, 20002: 200042, 20007: 200126}
GATE = {20000: 2, 20002: 200056, 20007: 200125}
STRUCTURE = {20001: 200000, 20002: 200042, 20007: 200126}
FILTER_TYPE = 1000010
LOOPS = {6: 5, 200080: 200079}
CLIENT = {20002: 2001, 20007: 4000}
HOST = {71: '在目标实体上挂接服务器节点图，创建时触发。以玩家为目标的示例应挂玩家模板。',
 36: '在持有整型自定义变量的实体上挂接服务器节点图，变量变化时触发。核对事件源实体类型。',
 826: '需启用悬浮交互页，接收操作玩家实体。目标控件、变量和消息模板须在关卡中存在。',
 373: '仅在关卡实体上监听销毁事件，读取该事件提供的阵营。',
 200042: '将技能节点图接入适用的角色或造物技能，从节点图开始入口执行。',
 200126: '将节点图接入造物自主逻辑，从按顺序唯一执行的第一个出口进入。'}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def wrap(recipe, enabled=False):
    result = deepcopy(recipe)
    body = result['steps'][-1]
    k = body['graphKind']
    require(k in START and type(enabled) is bool, '不是可接执行入口的图种')
    target = body['nodes'][-1]['def']
    require(g._specs()[f'{target}:{k}']['execIn']['count'], '无执行输入，请直接使用原始配方')
    if target == 22 and body['nodes'][0]['def'] == 36:
        body['nodes'][0] = {'def': 826}
    if target == 250 and [v['def'] for v in body['nodes']] == [36, 373, 250]:
        body['nodes'][1] = {'def': 249}
        body['edges'] = [{'kind': 'data', 'from': [1, 0], 'to': [2, 0]}, {'kind': 'data', 'from': [1, 0], 'to': [3, 0]}, {'kind': 'data', 'from': [2, 0], 'to': [3, 1]}]
    op = {key: body[key] for key in ('op', 'name', 'graphId', 'graphKind')}
    op['typedServer' if k == 20000 else 'typedClient'] = VERSION
    op.update(body=body, enabled=enabled)
    result['steps'][-1] = op
    return result


def _exec(src, dst, slot=0):
    return (src, 2, 0, dst, 1, slot)


def _pin(dst, slot=0):
    c = g._compiler()
    signature = c._graph_pin_sig(2, 0)
    return _m(4, _raw(1, signature), _raw(2, signature), _raw(5, c._graph_connection(dst, 1, slot)))


def _aux(d, k, pos, dst, values, x):
    c = g._compiler()
    if d != START[k] or k == 20000:
        g._definition(d, k, 'beyond')
    else:
        require(d in (200042, 200126) and CLIENT[k] == c._kind_mirror()['byKey'][k, d]['mirrorKind'][3], '客户端入口类型签名不一致')
    spec = g._specs()[f'{d}:{k}']
    require(len(spec['valueInputs']) == len(values) and g._port(d, k, 2, 0)['kind'] == 2, '入口或分支引脚已变化')
    mirror = c._kind_mirror()['byKey'][k, d]['mirrorKind']
    require(mirror[:3] == [10001, k, 22000], '错误的辅助节点类别')
    constants = [g._constant(d, k, i, v)[0] for i, v in enumerate(values)]
    return _m(3, _v(1, pos), _raw(2, c._graph_kind_record(d, k)), _raw(3, c._kind_kind_record(mirror)), _pin(dst), *constants, gc.Field(5, gc.WIRE_32BIT, value=c._graph_float32_bits(x)), *c._kind_node_extra(d, k))


def _links(record):
    out = []
    for n in record.nodes:
        for e in g.edges.parse_connections(n):
            require(e.signature_mirrored, '执行或数据连线的双签名不一致')
            out.append((e.source_node, e.source_kind, e.source_index, e.target_node, e.target_kind, e.target_index))
    return sorted(out)


def _replace(data, record, nodes):
    container = gc.decode_container(data)
    top = gc.parse_fields(container.payload)
    ix = g.ng._table_index(top)
    table = top[ix].children()
    old = _m(1, _m(1, *record.raw))
    require(table.count(old) == 1, '目标节点图无法唯一定位')
    raw = [f for f in record.raw if f.number != 3]
    raw.extend(nodes)
    table[table.index(old)] = _m(1, _m(1, *sorted(raw, key=lambda f: f.number)))
    top[ix] = _m(10, *table)
    return g.ng._rebuild(container, gc.encode_fields(top))


def _augment(fields, dst, slot=0, reroute=False):
    result = list(fields)
    existing = [f for f in fields if f.number == 4 and g._pin_key(f) == (2, 0)]
    if reroute:
        result.remove(g._one(existing, '已有的执行出口'))
    else:
        require(not existing, '不能重复驱动执行出口')
    result.append(_pin(dst, slot))
    return _m(3, *sorted(result, key=lambda f: f.number))


def client_warning(k, definitions):
    if k in STRUCTURE and STRUCTURE[k] not in definitions:
        key = f'{STRUCTURE[k]}:{k}'
        return [f"图中缺少{g._specs()[key]['name']}（{key}），仅作片段。组装完整图请参照 describe('graph').clientStructures 中的示例。"]
    return []


def _filter_node(node):
    rest = [f for f in node.fields if f.number != 4]
    c = g._compiler()
    for index, tag in enumerate((5, 13)):
        sig = c._graph_pin_sig(3, index)
        old = g._one([p for p in node.fields if p.number == 4 and g._pin_key(p) == (3, index)], '过滤器输入')
        wire = [p for p in old.children() if p.number == 5]
        require(len(wire) == 1 - index and g._port(200000, 20001, 3, index)['serverParamType'] == tag, '过滤器只允许布尔结果线和固定返回类型')
        value = _m(106, _v(1, FILTER_TYPE)) if index else _m(106)
        slot = _m(3, _v(1, 6), _m(4, _v(1, 2), _m(101, _v(2, tag))), value)
        rest.append(_m(4, _raw(1, sig), _raw(2, sig), slot, _v(4, tag), *wire))
    return _m(3, *sorted(rest, key=lambda f: f.number))


def _structure(data, op, k):
    g._keys(op, ('op', 'typedClient', 'graphId', 'graphKind', 'name', 'nodes', 'edges', 'clientStructure'))
    require(op['typedClient'] == VERSION and op['clientStructure'] is True and (k in STRUCTURE) and (g._mode(data) == 'beyond'), '只支持超限客户端已知配置中的图结构')
    d = STRUCTURE[k]
    defs = [n['def'] for n in op['nodes']]
    require(defs and defs[0] == d and (defs.count(d) == 1), '客户端起止节点必须唯一且位于 nodes 第一个')
    key = f'{d}:{k}'
    import graph73_delta
    schema = copy(g._schema.get() or graph73_delta._schema())
    schema.specs = {**schema.specs, key: {**schema.specs[key], 'mode': 'beyond'}}
    token = g._schema.set(schema)
    try:
        body = {key: value for key, value in op.items() if key not in ('typedClient', 'clientStructure')}
        built, receipt = g.apply(data, body)
        record = g._record(built, op['graphId'])
        first = record.nodes[0]
        links = _links(record)
        link = g._one([e for e in links if e[0] == 1 or e[3] == 1], '已知配置起止节点的唯一连线')
        if k == 20001:
            require(link[1] == 4 and link[3:] == (1, 3, 0) and (g._read_constant(first, k, 1) == FILTER_TYPE), '过滤器需要布尔结果数据线和固定的返回类型')
            nodes = [_filter_node(first), *(_m(3, *n.fields) for n in record.nodes[1:])]
            built = _replace(built, record, nodes)
            final = g._record(built, op['graphId'])
            require(g.ng.read_level_table(built)[2] and final.header == record.header and (final.name == record.name) and ([_m(3, *n.fields) for n in final.nodes] == nodes) and (_links(final) == links) and (g._read_constant(final.nodes[0], k, 1) == FILTER_TYPE), '过滤器端口和返回类型读回失败')
        else:
            dst = link[3]
            require(link == _exec(1, dst) and (k != 20007 or defs[dst - 1] == 200128), '起点只开放首个执行出口，造物入口须连到切换自身执行状态')
            expected = _aux(d, k, 1, dst, [], -400)
            require([f for f in expected.children() if f.number not in (5, 6)] == [f for f in first.fields if f.number not in (5, 6)], '入口编码与已知配置不一致')
        return (built, {**receipt, 'clientStructure': key, 'runtimeVerified': False})
    finally:
        g._schema.reset(token)


def create(data, op):
    k = g._integer(op.get('graphKind'), 'graphKind')
    if 'clientStructure' in op:
        return _structure(data, op, k)
    selector = 'typedServer' if k == 20000 else 'typedClient'
    g._keys(op, ('op', selector, 'graphId', 'graphKind', 'name', 'body', 'enabled'))
    body = op['body']
    require(k in START and op[selector] == VERSION and (g._mode(data) == 'beyond') and (type(op['enabled']) is bool), '只允许指定图种的超限入口配方和显式布尔开关')
    require(isinstance(body, dict) and op['op'] == 'graph.create' and all((body.get(key) == op[key] for key in ('op', 'graphId', 'graphKind', 'name'))) and (VERSION not in (body.get('typedServer'), body.get('typedClient'))), '入口与主体不匹配或嵌套')
    built, receipt = g.apply(data, body)
    record = g._record(built, op['graphId'])
    target = len(body['nodes'])
    defs = [n['def'] for n in body['nodes']]
    d = defs[-1]
    g._port(d, k, 1, 0)
    require(len(record.nodes) == target and [n.index for n in record.nodes] == list(range(1, target + 1)), '主体节点必须顺序编号')
    starts = [(ix, num) for ix, num in enumerate(defs[:-1], 1) if g._specs()[f'{num}:{k}']['execOut']['count']]
    require(len(starts) <= 1 and all((num in HOST for _, num in starts)), '不能将不同事件输出混用')
    start, event = starts[0] if starts else (target + 1, START[k])
    require(not (d == 22 and event == 36), '设置自定义变量会重新触发变量变化事件')
    gate = target + 1 + int(not starts)
    loop = gate + 1 if d in LOOPS else None
    require((loop or gate) <= 3000 and g._port(GATE[k], k, 2, 0)['name'] == '是', '节点过多或分支出口已变化')
    old_links = _links(record)
    flow = [edge for edge in old_links if edge[1] == 2]
    require(not flow or (starts and flow == [_exec(start, target)]), '主体原有执行线无法安全调整')
    expected = [e for e in old_links if e[1] == 4] + [_exec(start, gate), _exec(gate, loop or target)]
    nodes = [_m(3, *node.fields) for node in record.nodes]
    if starts:
        g._port(event, k, 2, 0)
        nodes[start - 1] = _augment(record.nodes[start - 1].fields, gate, reroute=bool(flow))
    else:
        nodes.append(_aux(event, k, start, gate, [], -1400))
    nodes.append(_aux(GATE[k], k, gate, loop or target, [op['enabled']], -950))
    if loop:
        parent = LOOPS[d]
        require(g._port(parent, k, 1, 1)['name'] == '跳出循环' and g._port(parent, k, 2, 0)['name'] == '循环体', '跳出循环必须接回有限循环的跳出入口')
        g._port(d, k, 2, 0)
        nodes[target - 1] = _augment(record.nodes[target - 1].fields, loop, 1)
        nodes.append(_aux(parent, k, loop, target, [1, 1], -500))
        expected += [_exec(loop, target), _exec(target, loop, 1)]
    result = _replace(built, record, nodes)
    final = g._record(result, op['graphId'])
    require(g.ng.read_level_table(result)[2] and final.header == record.header and (final.name == record.name) and ([_m(3, *n.fields) for n in final.nodes] == nodes), '带入口的图读回失败')
    require(_links(final) == sorted(expected), '执行线或数据线的起终点读回不一致')
    require(g._read_constant(final.nodes[gate - 1], k, 0) == op['enabled'], '入口开关读回不一致')
    if loop:
        require([g._read_constant(final.nodes[loop - 1], k, i) for i in range(2)] == [1, 1], '循环边界不一致')
    wires = [list(e) for e in sorted(expected) if e[1] == 2]
    return (result, {**receipt, 'nodes': len(nodes), 'edges': len(expected), 'target': target, 'constants': receipt['constants'] + 1 + 2 * int(bool(loop)), 'gate': gate, 'loop': loop, 'event': event, 'start': start, 'execution': wires, 'enabled': op['enabled'], 'host': HOST[event], 'runtimeVerified': False})
