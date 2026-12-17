from __future__ import annotations
from contracts import load, pairs
import math
import engine
import gil_container as gil
import graph_ops as graph
from graph_ops import _m, _v
import system_ops as sysops
import level_directory
import media_ops
import world_ops
import combat_installed
import combat_vehicle
import combat_save
import combat_components
import combat_status
SKILL, START = (20002, 200042)
CLIENT = {'vehicleBoost', 'skillVariable', 'aimFinish', 'localProjectile'}


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def unique(seq, why):
    return graph._one(list(seq), why)


def node(d, args=None):
    return {'def': d, 'inputs': {str(i): x for i, x in (args or {}).items()}}


def link(a, b, i=0, j=0, kind='data'):
    return {'kind': kind, 'from': [a, i], 'to': [b, j]}


def recipe(op, a, gid, name):
    nodes, edges = ([], [])
    kind = SKILL if op in CLIENT else 20000

    def add(d, values=None, source=None, wires=()):
        nodes.append(node(d, values))
        pos = len(nodes)
        if source:
            edges.append(link(source, pos, kind='exec'))
        for from_node, source_pin, target_pin in wires:
            edges.append(link(from_node, pos, source_pin, target_pin))
        return pos
    if kind == SKILL:
        event = add(START)
        if op == 'aimFinish':
            add(200288, source=event)
        elif op == 'vehicleBoost':
            direction = a['direction']
            mag = math.hypot(*direction)
            require(mag > 1e-06, '速度方向不能是零向量')
            mover = add(200295)
            add(200304, {1: a['speed'], 2: {'vector3': [x / mag for x in direction]}, 3: a['seconds']}, event, [(mover, 0, 0)])
        elif op == 'skillVariable':
            add(200257 if a['operation'] == 'set' else 200258, {0: a['variableId'], 1: a['value']}, event)
    elif op == 'threat':
        event = add(304)
        add(599, {2: a['threat']}, event, [(event, 2, 0), (event, 0, 1)])
    elif op == 'hitEffect':
        event = add(304)
        add(93, {0: a['assetId'], 2: a['socket'], 3: True, 4: True, 5: {'vector3': a['offset']}, 6: {'vector3': a['rotation']}, 7: a['scale'], 8: a['sound']}, event, [(event, 0, 1)])
    elif op in {'mapSwitch', 'control', 'groupCooldown', 'skillResource', 'instanceSet', 'instanceAdd'}:
        event = add(307)
        if op in ('instanceSet', 'instanceAdd'):
            target = add(814, {1: a['slot'], 2: a['skillId']}, wires=[(event, 3, 0)])
            add(combat_installed.DEFS[op], {2: a['seconds'], 3: a['clamp']}, event, [(event, 3, 0), (target, 0, 1)])
        elif op in {'mapSwitch', 'control'}:
            player = add(259, wires=[(event, 3, 0)])
            if op == 'mapSwitch':
                switch = add(834, {1: a['mapId'], 2: a['visible']}, event, [(player, 0, 0)])
                if 'zoom' in a:
                    add(634, {1: a['zoom']}, switch, [(player, 0, 0)])
            elif a['follow']:
                add(837, source=event, wires=[(player, 0, 0), (event, 0, 1)])
            else:
                add(838, source=event, wires=[(player, 0, 0)])
        elif op == 'groupCooldown':
            multiplier = add(815, {1: a['groupId']}, wires=[(event, 3, 0)])
            length = add(204, {1: {'type': 'float', 'value': a['baseSeconds']}, 2: 302}, wires=[(multiplier, 0, 0)])
            nodes[length - 1]['outputs'] = {'0': 'float'}
            add(739, {1: a['slot'], 3: a['clamp']}, event, [(event, 3, 0), (length, 0, 2)])
        else:
            if a['operation'] == 'set':
                require(a['amount'] >= 0, '资源目标值不能为负数')
            add(394 if a['operation'] == 'set' else 393, {1: a['resourceId'], 2: a['amount']}, event, [(event, 3, 0)])
    else:
        event = add({'created': 71, 'selected': 307, 'attacked': 304}[a.get('trigger', 'created')])
        host = [(event, 0, 0)]
        if op == 'loot':
            add(724, {1: 4351 if a['perPlayer'] else 4350}, event, host)
        elif op == 'navigation':
            if 'index' in a:
                add(790, {0: 41, 2: a['index'], 3: a['active']}, event, [(event, 0, 1)])
            else:
                add(789, {1: 41, 2: a['active']}, event, host)
        elif op == 'marker':
            all_players = add(248)
            action = add(636, {1: a['index']}, event, [*host, (all_players, 0, 2)])
            if a['track']:
                add(637, {1: a['index']}, action, [*host, (all_players, 0, 2)])
        elif op == 'spawnStatus':
            add(297, {2: a['statusId'], 3: a['layers'], 4: {'default': True}}, event, [*host, (event, 0, 1)])
        elif op == 'triggerSource':
            add(367, {1: 23, 2: a['active']}, event, host)
        elif op == 'launcher':
            add(302, {1: a['index']}, event, host)
        elif op in combat_installed.DEFS:
            fields = {1: a['index']}
            if op != 'forceSwitch':
                fields[2] = a['active']
            add(combat_installed.DEFS[op], fields, event, host)
        elif op == 'extraCollision':
            toggle = add(242, {1: a['index'], 2: a['active']}, event, host)
            if 'climbable' in a:
                add(243, {1: a['index'], 2: a['climbable']}, toggle, host)
        else:
            raise ValueError('未登记的战斗图操作')
    return {'op': 'graph.create', 'graphId': gid, 'graphKind': kind, 'name': name, 'nodes': nodes, 'edges': edges}


def register(data, gid, kind):
    tab_id, group = {SKILL: (14, 2200), 20000: (4, 800), 20010: (67, 7400)}[kind]
    tabs = sysops._tabs(data)
    tab = sysops._get_tab(tabs, tab_id)
    member = level_directory.Member(group, gid)
    require(all((m.group == group for m in tab.members)), '页签含有其他图种')
    require(not any((m.member_id == gid for t in tabs for m in t.members)), '编号已被其他页签占用')
    rows = sysops._field(gil.parse_fields(sysops._payload(data)), 6).children()
    rows[tab.index] = sysops._tab_body(tab, [*sysops._field(tab.raw, 3).children(), _m(5, _v(1, group), _v(2, gid))])
    result, after = sysops._tab_write(data, tabs, rows)
    require(sysops._get_tab(after, tab_id).members == tab.members + [member], '图页签写入后读回不符')
    return (result, {'id': tab_id, 'group': group, 'memberId': gid})


def client_graph(data, op, *, vehicle=False):
    require(op['nodes'][0] == node(START), '技能图必须为开始事件')
    flow = unique((e for e in op['edges'] if e['kind'] == 'exec'), '技能图起点')
    require(flow['from'] == [1, 0] and flow['to'][1] == 0, '只接受单动作技能图')
    body = {**op, 'nodes': op['nodes'][1:], 'edges': [link(e['from'][0] - 1, e['to'][0] - 1, e['from'][1], e['to'][1]) for e in op['edges'] if e != flow]}
    plan, pins, constants = graph._plan(body, 'beyond')
    require(not plan['genericLinks'] and (not plan['signalBindings']), '技能图不支持动态端口')
    plan['nodes'].insert(0, dict(definitionId=START, x=-330.0, y=0.0, genericDeclarations=[]))
    for e in plan['edges']:
        e['from'] += 1
        e['to'] += 1
    plan['edges'].insert(0, {'from': 0, 'fromKind': 2, 'fromIndex': 0, 'to': flow['to'][0] - 1, 'toKind': 1, 'toIndex': 0})
    compiler = graph._compiler()
    record = compiler._encode_graph_record(plan, compiler._node_ledger())
    fields = sysops._field(record.children(), 1).children()

    def encode(f):
        if f.number != 3:
            return f
        i = graph.dv.num(f.children(), 1) - 2
        if i < 0:
            return f
        return graph._insert_pins(f, {k: p for (which, k), p in pins.items() if which == i}, SKILL, {})
    body = [encode(f) for f in fields]
    entry = _m(1, _m(1, *body))
    result = compiler._insert_graph_record(data, entry)
    report = graph._check_created(result, plan, {(i + 1, k): v for (i, k), v in constants.items()})
    return (result, report)


def edit_guard(data, args):
    gid = args['graphId']
    original = graph._record(data, gid)
    require(original.header[2] == 20008, '应选择造物技能图 20008')
    require(any((level_directory.Member(6700, gid) in t.members for t in sysops._tabs(data))), '造物技能图未登记')
    hit = unique((n for n in original.nodes if n.definition_id == 200051 and n.index == args['nodeId']), '命中节点')
    values = {p.port_index: p.value for p in graph.edges.parse_values(hit)}
    require(values.get(8) == 402 and values.get(14) == 0, '仅支持实心扇形攻击盒')
    replacements = {4: args['damage'], 12: args['degrees'], 13: args['radius']}
    changes = {}
    for pin in gil._all(hit.fields, 4):
        key = graph._pin_key(pin)
        if key[0] != 3 or key[1] not in replacements:
            continue
        fields = pin.children()
        require(not gil._all(fields, 5), '不能替换连线输入')
        slot = sysops._field(fields, 3)
        val = sysops._field(slot.children(), 104)
        require(graph.dv.num(slot.children(), 1) == 4 and graph.dv.num(slot.children(), 2) == 1, '输入不是显式浮点数')
        value = graph._number(replacements[key[1]])
        changes[key[1]] = _m(4, *(_m(3, *(_m(104, gil.Field(1, 5, value=graph._compiler()._graph_float32_bits(value))) if p == val else p for p in slot.children())) if part == slot else part for part in fields))
    require(changes.keys() == replacements.keys(), '技能扇形参数不全')
    edited = _m(3, *(changes.get(graph._pin_key(p)[1], p) if p.number == 4 and graph._pin_key(p)[0] == 3 else p for p in hit.fields))
    container = gil.decode_container(data)
    top = gil.parse_fields(container.payload)
    old = _m(3, *hit.fields)

    def swap(f, depth):
        if depth == 0:
            return edited if f == old else f
        if f.number != (10, 1, 1)[3 - depth]:
            return f
        if depth == 1 and f.children() != original.raw:
            return f
        return _m(f.number, *(swap(p, depth - 1) for p in f.children()))
    after = graph.ng._rebuild(container, gil.encode_fields([swap(x, 3) for x in top]))
    out = graph._record(after, gid)
    changed = unique((n for n in out.nodes if n.index == hit.index), '回读命中节点')
    got = {p.port_index: p.value for p in graph.edges.parse_values(changed)}
    expected = {**values, **{k: graph._number(v) for k, v in replacements.items()}}
    require(got == expected, '命中参数回读失败')
    return (after, {'graphId': gid, 'nodeId': hit.index, 'damage': got[4], 'degrees': got[12], 'radius': got[13]})


def build(op, args, original):
    level, entities, existing = engine._read(original)
    require(graph._mode(original) == 'beyond', '仅支持超限关卡')
    data = original
    if op == 'creatureStrike':
        data, info = edit_guard(data, args)
    elif op == 'saveStructure':
        data, info = combat_save.generate(data, args)
    elif op == 'battleEffect':
        host = unique((e for e in entities if e.entity_id == args['entityId']), '受击目标')
        require(world_ops.inspect_object(host)['static'] is not True and media_ops._has_effect_slots(host), '要求带战斗特效槽的动态物件')
        media_ops._socket(args, host)
        data, info = combat_components.battle_effect(data, args)
    elif op in ('statusEffect', 'preloadStatus'):
        require(('entityId' in args) == ('layers' in args), '挂载初始状态需同时指定 entityId 和 layers')
        info = {}
        if op == 'statusEffect':
            data, info = combat_status.create(data, args)
        if 'entityId' in args:
            host = unique((e for e in entities if e.entity_id == args['entityId']), '初始状态宿主')
            require(world_ops.inspect_object(host)['static'] is not True, '静态物件不支持初始状态')
            data, attachment = combat_status.preload(data, args)
            info.update(attachment)
    else:
        gid = args['graphId']
        require(gid != level.level_id and gid not in existing.graph_ids, '图编号已被占用')
        step = recipe(op, args, gid, args.get('name', '战斗·' + op))
        info = {'definitions': [n['def'] for n in step['nodes']]}
        if op in CLIENT:
            data, info['graph'] = client_graph(data, step, vehicle=op == 'vehicleBoost')
        else:
            uid = args['entityId']
            host = unique((e for e in entities if e.entity_id == uid), '挂载宿主')
            require(world_ops.inspect_object(host)['static'] is not True, '静态物件不可用作触发宿主')
            require(engine._mounts(host) is not None and len(engine._mounts(host)) < 10, '宿主无法挂图或已达十图上限')
            if op == 'hitEffect':
                require(media_ops._has_effect_slots(host), '缺少受击特效槽')
                media_ops._socket(args, host)
            require(not args.get('importComponent'), '请先用编辑器在副本上配置组件')
            if op in combat_installed.DEFS:
                if op in {'pushNative', 'pushSwitch'}:
                    require(all((host.component(5, k) is not None for k in (81, 82))), '需具有 AI 和技能组件的造物')
                data, info['graph'] = combat_installed.create(data, step, op)
            else:
                data, info['graph'] = graph.apply(data, step)
            data, info['mount'] = graph.apply(data, {'op': 'graph.mount', 'entityId': uid, 'graphId': gid})
        data, info['tab'] = register(data, gid, info['graph']['graphKind'])
    if {'replaceGraphId', 'bindSkillId', 'cooldownMs'} & args.keys():
        require({'replaceGraphId', 'bindSkillId'} <= args.keys(), '同时提供 bindSkillId 与 replaceGraphId 才能改绑技能')
        data, info['binding'] = combat_vehicle.bind(data, args)
    require(data != original, '输入参数未引起变化')
    new, _, newgraphs = engine._read(data)
    engine._check_mount_budget(new)
    require(level.level_id == new.level_id, '关卡编号不应变化')
    after = {r.graph_id: r.raw for r in newgraphs.records}
    require(all((r.raw == after[r.graph_id] for r in existing.records if not (op == 'creatureStrike' and r.graph_id == args['graphId']))), '其他图发生变化')
    require(len(after) == len(existing.records) + int(op not in ('creatureStrike', 'saveStructure', 'battleEffect', 'preloadStatus', 'statusEffect')), '图数量变化超出预期')
    expected = {5, 6, 10} if op not in CLIENT else {4, 6, 10} if op == 'localProjectile' else {6, 10}
    if 'binding' in info:
        expected.update((15, 16))
    if op == 'saveStructure':
        expected = {10}
    if op in ('battleEffect', 'preloadStatus'):
        expected = {5}
    if op == 'statusEffect':
        expected = {6, 15, 16} | ({5} if 'entityId' in args else set())

    def roots(level):
        return {v.number: gil.encode_fields(gil._all(level.raw, v.number)) for v in level.raw}
    before, updated = (roots(level), roots(new))
    changed = sorted((k for k in before.keys() | updated.keys() if before.get(k) != updated.get(k)))
    require(set(changed) <= expected, f'计划外变化 {changed}')
    return (data, info)
