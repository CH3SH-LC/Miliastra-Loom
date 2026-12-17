from __future__ import annotations
from contracts import load, pairs
from functools import lru_cache
import graph_ops as g
from graph_ops import _m, _v, _text, _raw, gc, dv
import node_build_struct as structs
NEW = frozenset([863, 864, *range(4547, 4552), *range(4553, 4562)])
HELPERS = frozenset({1, 2, 66, 71, 242, 259, 307})
SELECTORS = {4553: (3, 2, 25, 73014), 4556: (4, 4, 26, 73017), 4560: (4, 2, 27, 73010)}
SCALARS = {3: 'int', 4: 'bool', 5: 'float', 6: 'string', 14: 'enum', 20: 'config-id'}


def need(ok, why):
    if not ok:
        raise ValueError(why)


@lru_cache(maxsize=24)
def ports(d):
    if d in HELPERS:
        spec = g._definition(d, 20000, 'beyond')
        need(g._compiler()._kind_mirror()['byKey'][20000, d]['mirrorKind'] == [10001, 20000, 22000, d], '辅助节点静态签名变化')
        return {(side, x['index']): g._port(d, 20000, side, x['index']) for side, items in enumerate([spec['execIn']['ports'], spec['execOut']['ports'], spec['valueInputs'], spec['valueOutputs']], 1) for x in items}
    if d == 300002:
        return {(3, 0): {'serverParamType': 5}, (3, 1): {'serverParamType': 5}, (3, 2): {'serverParamType': 5}, (4, 0): {'serverParamType': 25}}
    need(d in NEW, '未验证的辅助节点 ' + str(d))
    return pairs(load('extensions')['world'][str(d)])


def _literal(d, index, desc, value):
    tag = desc['serverParamType']
    need(tag in SCALARS, '需要匹配类型的数据线，不接受此参数常量')
    if d in HELPERS:
        pin, expected = g._constant(d, 20000, index, value)
        return (dv.one(pin.children(), 3, 2), expected)
    expected = g._scalar(SCALARS[tag], value)
    if tag == 14:
        need(d == 863 and index == 2 and (expected in (6720, 6721)), '物件模型参数生效类型应为 6720 覆盖或 6721 叠加')
    if tag == 20:
        need(expected > 0, '通知配置必须为正编号')
    if tag == 6:
        need(expected.strip() and len(expected) <= 80, '请指定非空事件名称')
    if d == 863 and tag == 5:
        need(0 <= expected <= 100, '模型百分比需在 0 到 100 之间')
    if d == 4557 and index == 0 or (d == 4558 and index == 2):
        need(expected > 0, '请求数量必须为正')
    encoded = expected & (1 << 64) - 1 if tag == 3 else expected
    return (_raw(3, g._compiler()._graph_param_record({'serverParamType': tag, 'value': encoded})), expected)


def _binding(tag, typ):
    if tag == 25:
        return structs._struct_binding(typ)
    uid = typ['id']
    if tag == 26:
        slot = _m(100, _v(1, 26), _v(2, 1), _m(100, _v(1, uid)))
        inner = _m(1, _v(1, 10002), _v(2, 10001), _m(101, _v(1, uid)))
        storage, body = (10002, 109)
    else:
        need(tag == 27, '未知泛型')
        kv = [_v(1, 30), _v(2, 25), _v(3, uid)]
        slot = _m(100, _v(1, 27), _v(2, 2), _m(101, *kv))
        inner = _m(1, _v(1, 10003), _m(102, *kv))
        storage, body = (10003, 112)
    concrete = _m(2, _v(1, storage), _m(4, _v(1, 1), slot), _m(body))
    configuration = _m(5, _v(4, 1), _m(100, inner))
    return _m(3, _v(1, 10000), _v(2, 1), _m(110, concrete, configuration))


def _pin(kind, index, *records):
    sig = g._compiler()._graph_pin_sig(kind, index)
    return _m(4, _raw(1, sig), _raw(2, sig), *records)


def _kind(n, d):
    return _m(n, _v(1, 10001), _v(2, 20000), _v(3, 22000), _v(5, d))


def _edges(nodes, edges):
    out = {}
    for edge in edges:
        g._keys(edge, ('from', 'to'), ('kind',))
        mode = edge.get('kind', 'exec')
        need(mode in ('exec', 'data'), '仅接受执行线、数据线')
        endpoints = []
        for leg, side in zip(('from', 'to'), (2, 1) if mode == 'exec' else (4, 3)):
            point = edge[leg]
            need(type(point) is list and len(point) == 2, '端点应为 [节点序号,端口序号]')
            n, i = (g._integer(point[0], leg, 1, len(nodes)), g._integer(point[1], leg))
            sig = ports(nodes[n - 1]['def'])
            need((side, i) in sig, f'节点 {n} 没有端口 {side}:{i}')
            endpoints.append(((n, side, i), sig[side, i]))
        (src, a), (dest, b) = endpoints
        need(src[0] < dest[0], '须按拓扑顺序声明节点')
        if mode == 'data':
            tag = b['serverParamType']
            need(tag and a['serverParamType'] == tag, '数据线两端类型不一致')
            if tag == 14:
                need(a['genericId'] == b['genericId'], '枚举类型不符')
            if tag == 25:
                need(nodes[src[0] - 1]['def'] == 300002, '需同一个结构体定义的拼装节点')
        key, val = (src, dest) if mode == 'exec' else (dest, src)
        need(key not in out, '单个输入或执行出口有多个连接')
        out[key] = val
    return out


def create(data, op):
    g._keys(op, ('op', 'typedNew', 'graphId', 'graphKind', 'name', 'nodes', 'edges'), ('structure', 'deferOutput'))
    need(g._mode(data) == 'beyond' and op['op'] == 'graph.create' and (op['graphKind'] == 20000) and (op['typedNew'] == '7.3'), '仅允许超限 7.3 服务端节点图')
    name = g._scalar('string', op['name'])
    ident = g._integer(op['graphId'], 'graphId', 1073741825, 1077936127)
    table, _, stable = g.ng.read_level_table(data)
    need(stable and ident not in table.graph_ids and (ident != gc.parse_level(gc.decode_container(data).payload).level_id), '图号冲突或底图无法无损读取')
    nodes = op['nodes']
    need(name.strip() and type(nodes) is list and (1 <= len(nodes) <= 3000) and (type(op['edges']) is list), '请指定图名、节点与连线')
    defs = []
    for n in nodes:
        g._keys(n, ('def',), ('inputs', 'x', 'y'))
        d = g._integer(n['def'], 'def', 1)
        defs.append(d)
        ports(d)
    need(set(defs) & NEW, '缺少 7.3 世界节点')
    dynamic = sorted(set(defs) & SELECTORS.keys())
    deferred = op.get('deferOutput', False)
    need(type(deferred) is bool and (not deferred or (dynamic and 4553 not in dynamic)), '只能为没有使用数据输出的事件推迟类型选择')
    need((bool(dynamic) and (not deferred)) == ('structure' in op), '结构体签名缺少或多余')
    typ = op.get('structure')
    need('structure' not in op or type(typ) is dict, '结构体声明应为对象')
    if typ is not None:
        structs._type(typ)
        need(not any((n.definition_id in range(structs.START, structs.START + 3) for r in table.records for n in r.nodes)), '已有同号结构体节点实例')
        data = structs._register(data, typ)
    connections = _edges(nodes, op['edges'])
    header = _m(1, _v(1, 10000), _v(2, 20000), _v(3, 21001), _v(5, ident))
    fields = [header, _text(2, name)]
    expected = {}
    for pos, node in enumerate(nodes, 1):
        d = node['def']
        signature = ports(d)
        values = node.get('inputs', {})
        need(type(values) is dict, '端口输入需为对象')
        literal = {g._index(k): v for k, v in values.items()}
        indexes = {i for side, i in signature if side == 3}
        wired = {ix for n, s, ix in connections if n == pos and s == 3}
        need(set(literal) | wired == indexes and (not set(literal) & wired), f'节点 {pos} 缺少输入或存在重复输入')
        if d == 4558 and {0, 1} <= literal.keys():
            need(g._scalar('int', literal[0]) <= g._scalar('int', literal[1]), '主键范围颠倒')
        if d == 300002:
            need(dynamic and set(node) <= {'def', 'inputs'}, '拼装节点须使用统一结构体声明和默认坐标')
            fields.append(structs._instance(pos, node, op))
            for i, v in literal.items():
                expected[pos, i] = g._scalar('float', v)
            continue
        body = [_v(1, pos), _kind(2, d)]
        if d not in SELECTORS:
            body.append(_kind(3, d))
        for side, ix in sorted(signature):
            desc = signature[side, ix]
            endpoint = connections.get((pos, side, ix))
            tag = desc['serverParamType']
            record = []
            if side == 3 and ix in literal:
                chunk, val = _literal(d, ix, desc, literal[ix])
                record.append(chunk)
                expected[pos, ix] = val
            if desc.get('storageKind') == 10000 and deferred:
                need(side == 4 and (pos, side, ix) not in connections.values(), '未绑定结构体输出不能接线')
                continue
            if desc.get('storageKind') == 10000:
                record.append(_binding(tag, typ))
            if side == 3 or record:
                record.append(_v(4, tag))
            if endpoint:
                record.append(_raw(5, g._compiler()._graph_connection(*endpoint)))
            if record:
                body.append(_pin(side, ix, *record))
        for ix, k, v in ((5, 'x', (pos - 1) % 7 * 440), (6, 'y', (pos - 1) // 7 * 440)):
            x = g._number(node.get(k, v))
            if x:
                body.append(structs._float(ix, x))
        fields.append(_m(3, *body))
    out = g._compiler()._insert_graph_record(data, _m(1, _m(1, *fields)))
    record = g._record(out, ident)
    need(record.raw == fields and len(record.nodes) == len(nodes) and (record.name == name), '节点图逐字段回读不一致')
    edges = []
    got = {}
    for pos, (d, n) in enumerate(zip(defs, record.nodes), 1):
        actual = structs.START if d == 300002 else d
        need((n.index, n.definition_id, n.second_kind_id) == (pos, actual, None if d in SELECTORS else actual), '节点身份不一致')
        for e in g.edges.parse_connections(n):
            need(e.signature_mirrored, '端口连线双签名不符')
            edges.append((e.source_node, e.source_kind, e.source_index, e.target_node, e.target_kind, e.target_index))
        for val in g.edges.parse_values(n):
            got[pos, val.port_index] = val.value
    intended = [a + b if a[1] == 2 else b + a for a, b in connections.items()]
    need(sorted(intended) == sorted(edges), '连线回读不符')
    need(expected == got, '常量回读不符')
    if typ is not None:
        need(dv.one(g._table(out), 6, 2) == structs._directory(typ), '结构体模式或镜像回读错误')
    return (out, dict(graphId=ident, graphKind=20000, name=name, nodes=len(nodes), constants=len(expected), edges=len(edges), definitions=[n.definition_id for n in record.nodes], selectorBindings=[{'definitionId': d, 'selectorId': SELECTORS[d][3]} for d in dynamic], needsEditorKernelBinding=dynamic, staticMirrorsVerified=not dynamic, structId=typ['id'] if typ else None, outputTypeDeferred=deferred, sampledDefinitions=[], runtimeVerified=False, networkCalled=False, installed=False))


def example(d, graph_id=None, event='本地回读', count=1, low=1, high=100, config=1, structure=None):
    need(d in NEW, '未知世界节点')
    op = {'op': 'graph.create', 'typedNew': '7.3', 'name': load('recipes')[str(d) + ':20000']['name'], 'graphId': graph_id, 'graphKind': 20000, 'nodes': [], 'edges': []}

    def node(definition, values=None):
        item = {'def': definition}
        if values:
            item['inputs'] = {str(i): v for i, v in values.items()}
        op['nodes'].append(item)
        return len(op['nodes'])

    def edge(a, b, output=0, index=0, exec_line=False):
        op['edges'].append({'kind': 'exec' if exec_line else 'data', 'from': [a, output], 'to': [b, index]})

    def trigger(a, b):
        edge(a, b, exec_line=True)

    def listener(definition):
        start = node(definition)
        log = node(1)
        trigger(start, log)
        edge(start, log)
    if d in SELECTORS:
        if structure is not None:
            op['structure'] = structure
    if d in (863, 864):
        start = node(71)
        query = node(864)
        edge(start, query)
        change = node(863, {1: True, 2: 6720, 3: 20.0} if d == 863 else {1: True})
        trigger(start, change)
        edge(start, change)
        edge(query, change, 3, 4)
        if d == 864:
            edge(query, change, 1, 2)
            edge(query, change, 2, 3)
    elif d in (4549, 4550, 4555, 4556, 4560):
        listener(d)
    elif d in (4547, 4559):
        start = node(4550)
        request = node(d, {1: event})
        trigger(start, request)
        edge(start, request, 2, 0)
        if d == 4547:
            listener(4549)
    else:
        start = node(307)
        player = node(259)
        edge(start, player, 3)
        allowed = node(4561)
        edge(player, allowed)
        branch = node(2)
        trigger(start, branch)
        edge(allowed, branch)
        if d in (4551, 4553):
            credential = node(4551)
            edge(player, credential)
            if d == 4553:
                assemble = node(300002, {i: f['default'] for i, f in enumerate(op['structure']['fields'])})
                send = node(4553, {3: event, 4: config})
                trigger(branch, send)
                edge(credential, send)
                edge(player, send, 0, 1)
                edge(assemble, send, 0, 2)
                listener(4555)
            else:
                trigger(branch, node(1, {0: event}))
        elif d == 4548:
            req = node(4548, {1: event})
            trigger(branch, req)
            edge(player, req)
            listener(4550)
        elif d == 4554:
            req = node(4554, {1: config, 2: event})
            trigger(branch, req)
            edge(player, req)
        elif d in (4557, 4558):
            req = node(d, {0: count, 1: event} if d == 4557 else {0: low, 1: high, 2: count, 3: event})
            trigger(branch, req)
        else:
            trigger(branch, node(1, {0: event}))
    return op
