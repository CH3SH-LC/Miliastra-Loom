from __future__ import annotations
from contracts import load, pairs
import struct
import gil_container as g
import graph_ops as graph
import library_ops as lib
import system_ops as s
from graph_ops import _m, _v, _text
RECEIVER = 'projectile.receiver'
DUAL = 'objectAndHitbox'
CREATURE = 'creatureHitbox'
OPS = {'projectile.receiver': {'description': '在未挂图的动态木箱上配置三米长方体受击区。', 'required': ['id'], 'optional': []},
 'projectile.configure': {'description': '7.2 超限，layer 取 objectAndHitbox 时使用 7 m/s '
                                         '直线和受击盒、物件自身碰撞双层，creatureHitbox 限 1405 造物受击盒。样品须先配置 attack 能力并由 '
                                         '253 调用 '
                                         '303。省略则复现旧版。将同源样品上明确指定的创建、命中、超时图移入未布设的物件元件，加入直线投射运动器与命中检测。用服务端 '
                                         '256 发射。',
                          'required': ['id', 'sourceEntityId', 'graphIds'],
                          'optional': ['layer']}}


def _float(n, value):
    bits, = struct.unpack('<I', struct.pack('<f', value))
    return g.Field(n, g.WIRE_32BIT, value=bits)


def _mover():
    linear = _m(11, _m(1, _float(3, 15.0)), _float(2, 10.0), _float(3, 2.0))
    return _m(7, _v(1, 11), _v(2, 1), _m(21, _m(1, _v(1, 1), linear, _text(502, '直线投射物')), _v(501, 1)))


def _detector():
    shape = _m(11, _m(1, _float(2, 0.5)), _m(2, *[_float(i, 1.0) for i in (1, 2, 3)]), _m(3))
    region = _m(1, shape, _text(502, '区域1'), _v(503, 1))
    return _m(7, _v(1, 12), _v(2, 1), _m(22, region, _v(2, 1), _v(3, 2102), _float(4, 0.5), _m(6), _m(7)))


def _packed(n, *values):
    return g.Field(n, g.WIRE_LENGTH, data=b''.join((g.write_varint(i) for i in values)))


def _saved_detector(mixed=False):
    parts = _detector().children()
    zone = s._field(parts, 22).children()
    return _m(7, *parts[:-1], _m(22, *zone, _v(8, 2006 if mixed else 2005), _packed(9, 1405, 1404, 1402), _packed(13, 2601, 2605) if mixed else _packed(13, 2601), _v(501, 1), _v(503, 13), _v(1002, 1)))


def _creature_detector():
    sensor = _saved_detector().children()
    zone = s._field(sensor, 22).children()
    changes = {8: _v(8, 2006), 9: _packed(9, 1405)}
    return _m(7, *sensor[:-1], _m(22, *(changes.get(x.number, x) for x in zone)))


def _creature_ability(data, preview, ids):
    from ability_ops import _read_ability
    action = s._one((x for x in g._all(preview.children(), 5) if lib._kind(x) == 14), '能力单元')
    detail = _read_ability(action)
    record = graph._record(data, ids[1])
    calls = [n for n in record.nodes if n.definition_id == 303]
    names = [v.value for n in calls for v in graph.edges.parse_values(n) if v.port_index == 5]
    s._require(detail['kind'] == 'attack' and len(calls) == 1 and (names == [detail['name']]), '造物命中图必须调用同名攻击能力')
    return detail


def _saved_mover(slow=False):
    linear = _m(11, _m(1, _float(3, 7.0))) if slow else _m(11, _m(1, _float(3, 15.0)), _float(2, 10.0), _float(3, 2.0))
    return _m(7, _v(1, 11), _v(2, 1), _m(21, _m(1, _v(1, 1), linear, _text(502, '直线投射')), _v(501, 1)))


def _receiver():
    shape = _m(11, _m(1, _float(2, 1.427978515625)), _m(2, *[_float(i, 3.0) for i in (1, 2, 3)]), _m(3))
    region = _m(3, shape, _text(502, '区域1'), _v(503, 1))
    return _m(7, _v(1, 19), _v(2, 1), _m(29, _m(1, _v(1, 1), _v(2, 1), region, _text(502, '受击盒1'))))


def _install_receiver(data, root, tabs, action):
    key = lib._object_id(action['id'])
    raw = s._one((r for r in lib._rows(root, 5) if lib._kind(r) == key), '受击目标实例')
    obj = s._one((e for e in lib.w.eg.read_entity_records_blob(data) if e.entity_id == key), '受击目标物件')
    s._require(lib.w._is_object(obj) and (not lib.w._static_flag(obj)) and (s._field(raw.children(), 2) == _m(2, _v(1, 20002273), _v(2, 1))) and (lib._id(raw.children(), 8) == 20002273), '仅支持已验证的独立动态箱体，不覆盖元件引用或静态物件')
    s._require(s._get_tab(tabs, 3).members.count(lib._member(200, key)) == 1, '受击目标尚未登记')
    blank = _m(7, _v(1, 19), _v(2, 1), _m(29))
    slots = [k for k in g._all(raw.children(), 7) if lib._kind(k) == 19]
    s._require(slots == [blank], '需要仅含一个空白受击盒的动态物件')
    updated = _m(1, *(_receiver() if p == blank else p for p in raw.children()))
    changed = s._wrap(g.encode_fields(_swap(root, 5, raw, updated)))
    records = lib._rows(g.parse_fields(s._payload(changed)), 5)
    s._require([r for r in records if lib._kind(r) == key] == [updated], '受击盒读回不一致')
    return (changed, dict(id=key, shape='box', size=[3.0, 3.0, 3.0], center=[0.0, 1.427978515625, 0.0], runtimeVerified=False))


def _wrapper(row):
    return s._one((f for f in g._all(row.children(), 6) if lib._kind(f) == 3), '物件挂图组件')


def _swap(root, k, old, new):
    table = s._field(root, k).children()
    s._require(table.count(old) == 1, '原始记录不唯一')
    return lib._table(root, k, [new if r == old else r for r in table])


def _check_events(data, ids):
    s._require(type(ids) is list and len(ids) == 3 and all((type(v) is int for v in ids)) and (len(set(ids)) == 3), '投射物须明确指定三张不同的生命周期图')
    records = {r.graph_id: {n.definition_id for n in r.nodes} for r in graph.ng.read_level_table(data)[0].records if r.graph_id in ids}
    for gid, required in zip(ids, ({71, 79}, {253, 69}, {83, 69})):
        s._require(required <= records.get(gid, set()), '生命周期图缺少创建定时、碰撞销毁或超时销毁')


def _read(data, root, tabs, key):
    preview, _ = lib._bindings(root, tabs, key)
    parts = g._all(preview.children(), 7)
    movers = [f for f in parts if lib._kind(f) == 11]
    sensors = [f for f in parts if lib._kind(f) == 12]
    detail = {}
    action = None
    if movers == [_saved_mover(True)] and sensors == [_creature_detector()]:
        detail = dict(layers=[2601], entityTypes=[1405], factionFilter=2006, velocity=[0.0, 0.0, 7.0])
        action = _creature_ability(data, preview, graph.gm._mounted(_wrapper(preview).children()))
    elif movers == [_saved_mover(True)] and sensors == [_saved_detector(True)]:
        detail = dict(layers=[2601, 2605], entityTypes=[1405, 1404, 1402], factionFilter=2006, velocity=[0.0, 0.0, 7.0])
    elif movers == [_saved_mover()] and sensors == [_saved_detector()]:
        detail = dict(layers=[2601], entityTypes=[1405, 1404, 1402], factionFilter=2005)
    else:
        s._require(movers == [_mover()] and sensors == [_detector()], '缺少或存在不同版本的运动器或命中检测')
    ids = graph.gm._mounted(_wrapper(preview).children())
    _check_events(data, ids)
    return dict(**lib._read(root, tabs, key), graphIds=ids, movement='linear', createNode=256, contactEvent=253, destroyNode=69, detectorRegion='区域1', attackAction=action, **detail)


def apply(data, op):
    s._require(op.get('op') in OPS, '未知投射物操作')
    graph._keys(op, ('op', *OPS[op['op']]['required']), OPS[op['op']]['optional'])
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42) and s._field(root, 43).data.startswith(b'7.2.'), '仅支持 7.2 超限元件')
    tabs = s._tabs(data)
    if op['op'] == RECEIVER:
        return _install_receiver(data, root, tabs, op)
    dual = op.get('layer') == DUAL
    targeted = op.get('layer') == CREATURE
    s._require('layer' not in op or dual or targeted, '不支持该投射物命中层')
    key, src, ids = (lib._object_id(op['id']), lib._object_id(op['sourceEntityId']), op['graphIds'])
    preview, instances = lib._bindings(root, tabs, key)
    s._require(not instances, '需尚未布设的元件，防止已有实例与定义不同步')
    s._require(not any((lib._kind(f) in (11, 12) for f in g._all(preview.children(), 7))), '拒绝覆盖已有运动器或命中检测')
    blank = _wrapper(preview)
    s._require(blank == _m(6, _v(1, 3), _m(13)), '拒绝覆盖元件挂图')
    donor = s._one((r for r in lib._rows(root, 5) if lib._kind(r) == src), '同源样品')
    mounted = _wrapper(donor)
    _check_events(data, ids)
    s._require(graph.gm._mounted(mounted.children()) == ids, '源物件挂图必须与明确指定的图完全一致')
    plain = _m(1, *(blank if f == mounted else f for f in donor.children()))

    def body(row):
        return [f for f in row.children() if f.number not in (1, 2) and (not (f.number == 5 and lib._kind(f) == 1))]
    s._require(body(plain) == body(preview), '只允许从同源未改动的动态物件转移生命周期图')
    parts = preview.children()
    s._require(parts[-1].number == 8, '预览结构不匹配')
    updated = _m(1, *(mounted if f == blank else f for f in parts[:-1]), _creature_detector() if targeted else _saved_detector(True) if dual else _detector(), _saved_mover(True) if targeted or dual else _mover(), parts[-1])
    root = _swap(root, 5, donor, plain)
    root = _swap(root, 8, preview, updated)
    root = _swap(root, 4, lib._definition(preview), lib._definition(updated))
    result = s._wrap(g.encode_fields(root))
    detail = _read(result, g.parse_fields(s._payload(result)), s._tabs(result), key)
    s._require(detail['graphIds'] == ids, '投射物挂图回读不同')
    return (result, detail)


def inspect(data):
    if graph._mode(data) != 'beyond':
        return []
    root = g.parse_fields(s._payload(data))
    if not g._all(root, 8):
        return []
    found = []
    for row in lib._rows(root, 8):
        try:
            if any((f in (_mover(), _saved_mover(), _saved_mover(True)) for f in g._all(row.children(), 7) if lib._kind(f) == 11)):
                found.append(_read(data, root, s._tabs(data), lib._ref(row)))
        except (ValueError, KeyError, TypeError, IndexError, graph.gm.GraphMountError):
            continue
    return found
