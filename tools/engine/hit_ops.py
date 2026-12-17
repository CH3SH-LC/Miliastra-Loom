from __future__ import annotations
from contracts import load, pairs
import gil_container as g
import graph_ops as graph
import level_directory as directory
import system_ops as s
from graph_ops import _m, _v, _raw
ACTION = 'skill.hitGraph'
OPS = {'skill.hitGraph': {'description': '为超限角色技能创建客户端命中图，登记在技能图页签。使用施放者实时位置及朝向。sector 为前方扇形，需 angle 角度，sphere '
                                   '为周围球形且不接受 angle。damage 是每个敌方目标的单次固定伤害。仍需在技能动画事件轨道引用此图。impact 可选。传入 '
                                   'reaction=launch 或 push、element 枚举编号、horizontal 和 vertical 冲量、stagger '
                                   '打断值与 effectScale 命中特效缩放。可再传 signal，打出攻击盒后通知角色的 392 事件。通知只代表施放，不代表命中。',
                    'required': ['graphId', 'name', 'shape', 'radius', 'damage'],
                    'optional': ['angle', 'impact', 'signal']},
 'skill.notifyGraph': {'description': '7.2 超限。技能时间轴只通知施放者 392，不附加原地攻击盒。应另写角色响应，如用 256 发射已配置的投射物。',
                       'required': ['graphId', 'name', 'signal'],
                       'optional': []}}
RELAY = 'skill.notifyGraph'
NOTIFY = 200039
KIND, TAB, GROUP = (20002, 14, 2200)
START, HIT, SELF, POSITION, ROTATION = (200042, 200051, 200033, 200030, 200031)
_NODES = ((START, -390, -380), (HIT, 10, -380), (SELF, -720, -110), (POSITION, -390, -180), (ROTATION, -390, -20))
_EDGES = ((1, 2, 2, 0), (3, 4, 4, 0), (3, 5, 4, 0), (4, 2, 4, 1), (5, 2, 4, 2))


def _values(op):
    sector = op['shape'] == 'sector'
    s._require(op['shape'] in ('sector', 'sphere'), '只支持 sector 或 sphere')
    s._require(sector == ('angle' in op), '仅扇形需指定角度')
    radius = s._float(op['radius'], '半径')
    damage = s._float(op['damage'], '伤害')
    s._require(radius > 0 and damage > 0, '半径和伤害必须大于零')
    values = {0: 2002, 3: 0.0, 4: damage, 6: 2102, 8: 402 if sector else 401, 16: 2601, 18: 1300, 20: 2202 if sector else 2203, 21: 2301, 24: True, 25: 10001041 if sector else 10006060, 27: 2501, 28: False, 40: 1.0 if sector else 1.45, 44: 3901 if sector else 3902}
    if sector:
        angle = s._float(op['angle'], '角度')
        s._require(0 < angle <= 360, '扇形角度应在 0 到 360 度之间')
        values.update({11: 3.0, 12: angle, 13: radius, 14: 0.0, 15: 450})
    else:
        values[10] = radius
    if 'impact' in op:
        impact = op['impact']
        graph._keys(impact, ('reaction', 'element', 'horizontal', 'vertical', 'stagger', 'effectScale'))
        mode = impact['reaction']
        s._require(mode in ('launch', 'push'), '受击反应须为 launch 或 push')
        element = s._uint(impact['element'], '元素')
        x, y, stagger, scale = (s._float(impact[key], key) for key in ('horizontal', 'vertical', 'stagger', 'effectScale'))
        s._require(x >= 0 and y >= 0 and (scale > 0) and (stagger >= 0) and ((y if mode == 'launch' else x) > 0), '挑飞需要向上冲量，击退需要水平冲量，缩放须为正值')
        values.update({18: element, 19: 0.0, 22: stagger, 40: scale, 44: 3904 if mode == 'launch' else 3903, 45: x, 46: y})
    if 'signal' in op:
        value = op['signal']
        s._require('impact' in op and isinstance(value, str) and value.strip() and value.isprintable() and (len(value.encode()) <= 64), '通知须配合 impact 并传入 1 至 64 字节可见文字')
    return values


def _pin(definition, kind, index, values, connection=None):
    compiler = graph._compiler()
    port = graph._port(definition, KIND, kind, index)
    storage, tag = (port['storageKind'], port['serverParamType'])
    explicit = kind == 3 and index in values
    value = values.get(index, 0) if explicit else 3200 if definition == HIT and index == 43 else 0
    if explicit:
        hint = graph.input_hint(definition, KIND, index)
        s._require(hint['literal'] in ('float', 'bool', 'int', 'enum'), '未知命中图参数类型')
        if hint['literal'] == 'enum':
            s._require(value in {o['value'] for o in hint['options']}, '命中图枚举不属于本端口')
    sig = compiler._graph_pin_sig(kind, index)
    body = [_v(1, storage)] if storage else []
    if explicit:
        body.append(_v(2, 1))
    body.append(_m(4, _v(1, 2), _m(101, _v(2, tag))))
    if storage == 7:
        body.append(_m(107, _m(1)))
    elif storage == 10002:
        body.append(_m(109))
    elif storage:
        s._require(storage in (1, 2, 4, 5, 6), '未知命中图存储类型')
        body.append(_raw(100 + storage, compiler._graph_value_payload(100 + storage, value)))
    pin = [_raw(1, sig), _raw(2, sig), _m(3, *body), _v(4, tag)]
    if connection is not None:
        pin.append(connection)
    if kind == 5:
        pin.append(_m(6, _v(1, 5), _v(2, 1), _m(100, _v(1, definition))))
    return _m(4, *pin)


def _typed_node(node, values):
    fields = node.children()
    definition = s._field(s._field(fields, 2).children(), 5, 0).value
    if definition == START:
        return node
    wires = {graph._pin_key(p): s._field(p.children(), 5) for p in g._all(fields, 4)}
    if definition == HIT:
        ports = [(3, i) for i in range(47)] + [(5, 0)]
    elif definition == SELF:
        ports = [(4, 0)]
    else:
        ports = [(3, 0), (4, 0)]
    pins = [_pin(definition, k, i, values if definition == HIT else {}, wires.get((k, i))) for k, i in ports]
    return _m(3, *(p for p in fields if p.number < 4), *pins, *(p for p in fields if p.number > 4))


def _plan(ident, name):
    nodes = [dict(definitionId=definition, x=x, y=y, genericDeclarations=[]) for definition, x, y in _NODES]
    edges = [{'from': a - 1, 'to': b - 1, 'fromKind': k, 'toKind': k - 1, 'fromIndex': 0, 'toIndex': index} for a, b, k, index in _EDGES]
    return dict(graphId=ident, name=name, graphKind=KIND, nodes=nodes, edges=edges, signalBindings={}, genericLinks={}, values=[])


def _entry(plan, values):
    c = graph._compiler()
    record = c._encode_graph_record(plan, c._node_ledger())
    fields = s._field(record.children(), 1).children()
    return _m(1, _m(1, *(_typed_node(f, values) if f.number == 3 else f for f in fields)))


def _cue_plan(ident, name):
    plan = _plan(ident, name)
    plan['nodes'].append(dict(definitionId=NOTIFY, x=460, y=-380, genericDeclarations=[]))
    plan['edges'].append(dict(plan['edges'][0], **{'from': 1, 'to': 5}))
    return plan


def _cue_entry(plan, signal, values):
    c = graph._compiler()
    record = c._encode_graph_record(plan, c._node_ledger())
    fields = s._field(record.children(), 1).children()
    target = g._all(fields, 3)[-1]

    def typed(field):
        if field.number != 3 or field is target:
            return field
        result = _typed_node(field, values)
        if s._field(s._field(field.children(), 2).children(), 5, 0).value != HIT:
            return result
        flow = s._one((p for p in g._all(field.children(), 4) if graph._pin_key(p) == (2, 0)), '落地后通知')
        body = result.children()
        return _m(3, *(p for p in body if p.number < 4), flow, *(p for p in body if p.number >= 4))
    fields = [typed(f) for f in fields]
    args = target.children()
    pins = []
    for i in range(3):
        port = graph._port(NOTIFY, KIND, 3, i)
        s._require((port['storageKind'], port['serverParamType']) == (5, 9), '技能通知端口不兼容')
        sig = c._graph_pin_sig(3, i)
        slot = [_v(1, 5)]
        if not i:
            slot.append(_v(2, 1))
        slot.append(_m(4, _v(1, 2), _m(101, _v(2, 9))))
        slot.append(_m(105, _raw(1, signal.encode())) if not i else _m(105))
        pins.append(_m(4, _raw(1, sig), _raw(2, sig), _m(3, *slot), _v(4, 9)))
    pins.append(_pin(NOTIFY, 5, 0, {}))
    node = _m(3, *(p for p in args if p.number < 4), *pins, *(p for p in args if p.number > 4))
    return _m(1, _m(1, *(node if f is target else f for f in fields)))


def _resaved_shape(raw):
    node = s._one((n for n in g._all(raw, 3) if s._field(s._field(n.children(), 2).children(), 5, 0).value == HIT), '命中节点')
    fields = node.children()
    pin = s._one((p for p in g._all(fields, 4) if graph._pin_key(p) == (3, 5)), '命中端口')
    contents = pin.children()
    slot = s._field(contents, 3)
    s._require(s._field(contents, 4, 0).value == 17 and [x.number for x in slot.children()] == [4], '未知的命中选择器')
    new_slot = _m(3, _v(1, 10002), *slot.children(), _m(109))

    def substitute(items, before, after):
        return [after if x is before else x for x in items]
    new_pin = _m(4, *substitute(contents, slot, new_slot))
    new_node = _m(3, *substitute(fields, pin, new_pin))
    return substitute(raw, node, new_node)


def _read(record, tabs):
    ident = record.graph_id
    member = directory.Member(GROUP, ident)
    s._require(s._get_tab(tabs, TAB).members.count(member) == 1, '技能图未登记')
    s._require(record.header == {1: 10000, 2: KIND, 3: 21001, 5: ident}, '技能图头错误')
    hit = record.nodes[1]
    pins = {graph._pin_key(f): f for f in g._all(hit.fields, 4)}

    def scalar(index):
        body = s._field(pins[3, index].children(), 3).children()
        storage = s._field(body, 1, 0).value
        raw = s._field(body, 100 + storage).children()
        if storage == 4 and (not raw):
            return 0.0
        value = s._field(raw, 1, g.WIRE_32BIT if storage == 4 else g.WIRE_VARINT)
        return graph.ng._float32(value) if storage == 4 else value.value
    sector = scalar(8) == 402
    result = dict(graphId=ident, graphKind=KIND, name=record.name, tabId=TAB, group=GROUP, shape='sector' if sector else 'sphere', radius=scalar(13 if sector else 10), damage=scalar(4), effect=scalar(25), effectScale=scalar(40), factionFilter=scalar(0), receiveHit=scalar(44), runtimeVerified=False)
    if sector:
        result['angle'] = scalar(12)
    if scalar(44) in (3903, 3904):
        result['impact'] = dict(reaction='launch' if scalar(44) == 3904 else 'push', element=scalar(18), horizontal=scalar(45), vertical=scalar(46), stagger=scalar(22), effectScale=scalar(40))
    if record.nodes[-1].definition_id == NOTIFY:
        first = g._all(record.nodes[-1].fields, 4)[0]
        payload = s._field(first.children(), 3).children()
        result['signal'] = s._field(s._field(payload, 105).children(), 1).data.decode()
        expected = _cue_entry(_cue_plan(ident, record.name), result['signal'], _values(result))
    else:
        expected = _entry(_plan(ident, record.name), _values(result))
    expected_raw = s._field(expected.children(), 1).children()
    s._require(expected_raw == record.raw or _resaved_shape(expected_raw) == record.raw, '技能命中图内容不一致')
    return result


def inspect(data):
    if graph._mode(data) != 'beyond':
        return []
    table = graph.ng.read_level_table(data)[0]
    items = []
    simple = [n[0] for n in _NODES]
    for record in table.records:
        if record.header.get(2) == KIND and [n.definition_id for n in record.nodes] in (simple, simple + [NOTIFY]):
            try:
                items.append(_read(record, s._tabs(data)))
            except (TypeError, ValueError, KeyError, IndexError):
                continue
    return items


def _notify_plan(ident, name):
    plan = _cue_plan(ident, name)
    plan['nodes'] = [plan['nodes'][0], dict(plan['nodes'][-1], x=0)]
    plan['edges'] = plan['edges'][:1]
    return plan


def _read_notify(record, tabs):
    ident = record.graph_id
    s._require(s._get_tab(tabs, TAB).members.count(directory.Member(GROUP, ident)) == 1, '缺少通知图页签')
    s._require([n.definition_id for n in record.nodes] == [START, NOTIFY], '非纯通知轨道')
    payload = s._field(g._all(record.nodes[1].fields, 4)[0].children(), 3)
    signal = s._field(s._field(payload.children(), 105).children(), 1).data.decode()
    expected = _cue_entry(_notify_plan(ident, record.name), signal, {})
    s._require(s._field(expected.children(), 1).children() == record.raw, '纯通知技能图未闭合')
    return dict(graphId=ident, graphKind=KIND, name=record.name, tabId=TAB, group=GROUP, signal=signal, serverEvent=392, hasHitbox=False, runtimeVerified=False)


def _match_notify(data, signal):
    import summon_ops as summon
    from dataclasses import replace
    root = g.parse_fields(s._payload(data))
    source = summon._host(root, 4)[-1]
    s._require(source == replace(summon._host(root, 5)[-1], number=7), '角色双挂不一致')
    result = []
    for ident in graph.gm._mounted(source.children()):
        row = graph._record(data, ident)
        if row.header.get(2) != 20000 or not row.nodes or row.nodes[0].definition_id != 392:
            continue
        if s._get_tab(s._tabs(data), 4).members.count(directory.Member(800, ident)) != 1:
            continue
        kinds = {s._field(n.fields, 1, 0).value: n.definition_id for n in row.nodes}
        values = {(s._field(n.fields, 1, 0).value, v.port_index): v.value for n in row.nodes for v in graph.edges.parse_values(n)}
        wires = [(c.source_node, c.source_kind, c.source_index, c.target_node, c.target_index) for n in row.nodes for c in graph.edges.parse_connections(n)]
        reachable = {1}
        for _ in range(len(kinds)):
            more = {t for f, k, _, t, _ in wires if k == 2 and f in reachable} - reachable
            if not more:
                break
            reachable.update(more)
        for f, k, port, t, dst in wires:
            if not (f == 1 and k == 4 and (port == 2) and (dst == 0) and (kinds.get(t) == 14) and (values.get((t, 1)) == signal)):
                continue
            branches = {x for i, j, p, x, q in wires if (i, j, p, q) == (t, 4, 0, 0) and kinds.get(x) == 2 and (x in reachable)}
            for a, b, c, d, e in wires:
                if a in branches and (b, c, e) == (2, 0, 0) and (kinds.get(d) == 256) and ((1, 4, 0, d, 3) in wires) and ((d, 0) in values):
                    result.append(dict(relayGraphId=ident, careerId=summon.CHARACTER, projectileId=values[d, 0]))
    return result[0] if len(result) == 1 else {}


def inspect_notify(data):
    if graph._mode(data) != 'beyond':
        return []
    records = graph.ng.read_level_table(data)[0].records
    candidates = []
    for record in records:
        if record.header.get(2) == KIND and [n.definition_id for n in record.nodes] == [START, NOTIFY]:
            try:
                item = _read_notify(record, s._tabs(data))
                candidates.append(item)
                item.update(_match_notify(data, item['signal']))
            except (TypeError, ValueError, KeyError, IndexError):
                continue
    return candidates


def apply(data, op):
    notify = op.get('op') == RELAY
    schema = OPS[RELAY if notify else ACTION]
    graph._keys(op, ('op', *schema['required']), schema['optional'])
    s._require(op['op'] in (ACTION, RELAY) and graph._mode(data) == 'beyond', '仅支持超限角色技能图')
    ident = s._uint(op['graphId'], '技能图 ID')
    s._require(1082130432 < ident < 1086324736, '超出角色技能图 ID 段')
    name = op['name']
    s._require(isinstance(name, str) and name.strip() and name.isprintable(), '技能图名称无效')
    values = {} if notify else _values(op)
    tabs = s._tabs(data)
    tab = s._get_tab(tabs, TAB)
    s._require(all((m.group == GROUP for m in tab.members)), '技能图目标页签不兼容')
    table, _, exact = graph.ng.read_level_table(data)
    s._require(exact and ident not in table.graph_ids and (not any((directory.Member(GROUP, ident) in t.members for t in tabs))), '技能图编号冲突')
    if 'signal' in op:
        if notify:
            value = op['signal']
            s._require(type(value) == str and value.isprintable() and value.strip() and (len(value.encode()) <= 64) and s._field(g.parse_fields(s._payload(data)), 43).data.startswith(b'7.2.'), '7.2 纯通知信号须为 1 至 64 字节的可见文字')
        plan = (_notify_plan if notify else _cue_plan)(ident, name)
        entry = _cue_entry(plan, op['signal'], values)
    else:
        plan = _plan(ident, name)
        entry = _entry(plan, values)
    result = graph._compiler()._insert_graph_record(data, entry)
    rows = s._field(g.parse_fields(s._payload(result)), 6).children()
    rows[tab.index] = s._tab_body(tab, [*s._field(tab.raw, 3).children(), _m(5, _v(1, GROUP), _v(2, ident))])
    result, after = s._tab_write(result, tabs, rows)
    graph._check_created(result, plan, {})
    if notify:
        detail = _read_notify(graph._record(result, ident), after)
        s._require(detail['signal'] == op['signal'], '纯通知信号回读不一致')
        return (result, detail)
    detail = _read(graph._record(result, ident), after)
    s._require(_values(detail) == values and op.get('signal') == detail.get('signal'), '技能图参数回读不符')
    return (result, detail)
