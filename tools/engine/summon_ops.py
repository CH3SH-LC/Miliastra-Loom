from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import gil_container as g
import graph_ops as graph
import hit_ops as hit
import logic_ops as logic
import system_ops as s
import level_directory as directory
from ui_ops import _sub
from graph_ops import _m, _v, _raw
CLIENT, RELAY = ('skill.summonGraph', 'skill.summonRelay')
OPS = {'skill.summonGraph': {'description': '新建超限召唤技能图。先以施放者为中心释放半径3.75米、伤害7的水波，再通知服务端。须接入动作轨道和同名角色召唤响应。',
                       'required': ['graphId', 'name', 'signal'],
                       'optional': []},
 'skill.summonRelay': {'description': '为超限角色双挂召唤响应。使用施放者的位置、朝向与阵营，限制全场同类数量。',
                       'required': ['graphId', 'name', 'clientGraphId', 'careerId', 'template', 'limit'],
                       'optional': []}}
NOTIFY = 200039
PULSE = dict(shape='sphere', radius=3.75, damage=7.0)
CLIENT_NODES = [f[0] for f in hit._NODES] + [NOTIFY]
CHARACTER = 1090519041


def _client_plan(ident, name):
    return hit._cue_plan(ident, name)


def _client_entry(plan, signal):
    return hit._cue_entry(plan, signal, hit._values(PULSE))


def _client_read(data, ident):
    record = graph._record(data, ident)
    member = directory.Member(hit.GROUP, ident)
    s._require(s._get_tab(s._tabs(data), hit.TAB).members.count(member) == 1, '缺少技能图页签')
    s._require([n.definition_id for n in record.nodes] == CLIENT_NODES, '目标并非召唤图')
    first = g._all(record.nodes[-1].fields, 4)[0]
    body = s._field(first.children(), 3).children()
    signal = s._field(s._field(body, 105).children(), 1).data.decode()
    expected = _client_entry(_client_plan(ident, record.name), signal)
    raw = s._field(expected.children(), 1).children()
    s._require(record.raw == raw or record.raw == hit._resaved_shape(raw), '通知图回读错误')
    return dict(graphId=ident, name=record.name, signal=signal, graphKind=hit.KIND, tabId=hit.TAB, group=hit.GROUP, effect=10006060, **PULSE, runtimeVerified=False)


def _client(data, op):
    ident = op['graphId']
    s._require(1082130432 < ident < 1086324736, '角色技能图编号越界')
    signal = op['signal']
    s._require(isinstance(signal, str) and signal.strip() and signal.isprintable() and (len(signal.encode()) <= 64), '技能口令无效')
    s._require(all((item['signal'] != signal for item in inspect(data))), '技能口令重复')
    tabs = s._tabs(data)
    tab = s._get_tab(tabs, hit.TAB)
    table, _, exact = graph.ng.read_level_table(data)
    s._require(exact and ident not in table.graph_ids and all((m.group == hit.GROUP for m in tab.members)) and (not any((directory.Member(hit.GROUP, ident) in t.members for t in tabs))), '图页签冲突')
    plan = _client_plan(ident, op['name'])
    result = graph._compiler()._insert_graph_record(data, _client_entry(plan, signal))
    rows = s._field(g.parse_fields(s._payload(result)), 6).children()
    rows[tab.index] = s._tab_body(tab, [*s._field(tab.raw, 3).children(), _m(5, _v(1, hit.GROUP), _v(2, ident))])
    result, _ = s._tab_write(result, tabs, rows)
    graph._check_created(result, plan, {})
    detail = _client_read(result, ident)
    s._require(detail['signal'] == signal, '技能口令回读错误')
    return (result, detail)


def _server_plan(op, signal):

    def node(n, inputs=None):
        return {'def': n, **({'inputs': inputs} if inputs else {})}

    def wire(src, dest, dport=0, sport=0, exec_=False):
        return {'from': [src, sport], 'to': [dest, dport], 'kind': 'exec' if exec_ else 'data'}
    nodes = [node(392), node(14, {'1': {'type': 'string', 'value': signal}}), node(2), node(320, {'0': op['template']}), node(142), node(230, {'1': {'type': 'int', 'value': op['limit']}, '2': 101}), node(2), node(99), node(589), node(252, {'0': op['template'], '5': True, '6': 1}), node(249), node(250)]
    flow = [wire(a, b, exec_=True) for a, b in [(1, 3), (3, 7), (7, 10), (10, 12)]]
    values = [wire(1, 2, 0, 2), wire(2, 3), wire(4, 5), wire(5, 6), wire(6, 7), wire(1, 8), wire(1, 9), wire(8, 10, 1), wire(8, 10, 2, 1), wire(1, 10, 3), wire(1, 10, 4), wire(9, 10, 7), wire(1, 11), wire(10, 12), wire(11, 12, 1)]
    return dict(op='graph.create', graphId=op['graphId'], name=op['name'], nodes=nodes, edges=flow + values)


def _host(root, section):
    sec = s._field(root, section)
    rows = sec.children()
    row = s._one((x for x in g._all(rows, 1) if s._field(x.children(), 1, 0).value == CHARACTER), '默认角色')
    parts = row.children()
    component = s._one((x for x in g._all(parts, 11 - section) if s._field(x.children(), 1, 0).value == 3), '角色挂载组件')
    return (sec, rows, row, parts, component)


def _relay(data, op):
    s._require(s._uint(op['careerId'], '角色编号') == CHARACTER, '仅支持默认角色')
    s._require(s._uint(op['template'], '造物模板') in (30002006, 30002007), '仅支持已验证的基础造物')
    graph._integer(op['limit'], '同类在场上限', 1, 4)
    client = _client_read(data, s._uint(op['clientGraphId'], '技能图编号'))
    root = g.parse_fields(s._payload(data))
    for sec in (4, 5):
        s._require(not s._field(_host(root, sec)[-1].children(), 13).children(), '角色已有挂载')
    created, detail = graph.apply(data, _server_plan(op, client['signal']))
    mounted, mount = graph.apply(created, dict(op='graph.mount', graphId=op['graphId'], entityId=CHARACTER))
    mounted, tab = logic._register_graph(mounted, 0, mount, True)
    root = g.parse_fields(s._payload(mounted))
    sec, rows, row, parts, old = _host(root, 4)
    copied = replace(_host(root, 5)[-1], number=7)
    updated = _m(1, *_sub(parts, old, copied))
    result = s._wrap(g.encode_fields(_sub(root, sec, _m(4, *_sub(rows, row, updated)))))
    root = g.parse_fields(s._payload(result))
    s._require(_host(root, 4)[-1] == copied == replace(_host(root, 5)[-1], number=7), '双挂回读失败')
    paired = _pair(result, client)
    s._require(paired == dict(relayGraphId=op['graphId'], careerId=CHARACTER, template=op['template'], limit=op['limit']), '召唤服务端回读失败')
    return (result, dict(graph=detail, client=client, mount=mount, graphTab=tab, limit=op['limit'], template=op['template'], runtimeVerified=False))


def _pair(data, client):
    root = g.parse_fields(s._payload(data))
    source = _host(root, 4)[-1]
    s._require(source == replace(_host(root, 5)[-1], number=7), '角色挂载不一致')
    candidates = []
    for ident in graph.gm._mounted(source.children()):
        try:
            candidates.append(_read_receiver(data, client, ident))
        except (TypeError, ValueError, KeyError, IndexError):
            continue
    return s._one(candidates, '召唤响应')


def _read_receiver(data, client, ident):
    s._require(s._get_tab(s._tabs(data), 4).members.count(directory.Member(800, ident)) == 1, '缺少服务图页签')
    record = graph._record(data, ident)
    s._require(record.header[2] == 20000 and len(record.nodes) == 12, '不兼容的服务图')
    values = {(i, v.port_index): v.value for i, n in enumerate(record.nodes, 1) for v in graph.edges.parse_values(n)}
    template, limit = (values[10, 0], values[6, 1])
    s._require(template in (30002006, 30002007) and 1 <= limit <= 4 and (values[2, 1] == client['signal']) and (values[4, 0] == template) and (values[6, 2] == 101) and (values[10, 5] == values[10, 6] == 1), '召唤约束不符')
    expected = _server_plan(dict(graphId=ident, name=record.name, template=template, limit=limit), client['signal'])
    edges = [(e.source_node, e.source_kind, e.source_index, e.target_node, e.target_index) for n in record.nodes for e in graph.edges.parse_connections(n)]
    wanted = [(e['from'][0], 2 if e['kind'] == 'exec' else 4, e['from'][1], *e['to']) for e in expected['edges']]
    s._require([n.definition_id for n in record.nodes] == [n['def'] for n in expected['nodes']] and sorted(edges) == sorted(wanted), '召唤链路不符')
    return dict(relayGraphId=ident, careerId=CHARACTER, template=template, limit=limit)


def inspect(data):
    if graph._mode(data) != 'beyond':
        return []
    result = []
    for record in graph.ng.read_level_table(data)[0].records:
        if [n.definition_id for n in record.nodes] == CLIENT_NODES:
            try:
                client = _client_read(data, record.graph_id)
            except (ValueError, TypeError, KeyError, IndexError):
                continue
            try:
                client.update(_pair(data, client))
            except (ValueError, TypeError, KeyError, IndexError):
                pass
            result.append(dict(client, relayLinked='relayGraphId' in client))
    return result


def apply(data, op):
    key = op.get('op')
    s._require(key in OPS and graph._mode(data) == 'beyond', '只支持超限召唤图')
    graph._keys(op, ('op', *OPS[key]['required']), OPS[key]['optional'])
    s._uint(op['graphId'], '节点图编号')
    s._require(isinstance(op['name'], str) and op['name'].strip() and op['name'].isprintable(), '节点图名称无效')
    return (_client if key == CLIENT else _relay)(data, op)
