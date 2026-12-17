from __future__ import annotations
from contracts import load, pairs
import gil_container as gil
import graph_ops as g
from graph_ops import _m, _v, _text
import library_ops as lib
import system_ops as sysops
import level_directory
import combat_presets
from combat_vehicle import require, get, assign, fetch, floating


def row(root, table, uid):
    return g._one([x for x in lib._rows(root, table) if lib._kind(x) == uid], f'表 {table} 编号 {uid}')


def paired(root, uid):
    a, b = (row(root, 15, uid), row(root, 16, uid))
    require(get(a, 2).value == 1 and get(b, 2).value == uid, '目标没有单位状态模板和实例')
    conf = fetch(a, [(4, 6), 21])
    require(conf.data == fetch(b, [(3, 6), 21]).data, '单位状态双表数据不一致')
    return (a, b, conf)


def check_tab(blob, uid):
    matches = [t.entry_id for t in sysops._tabs(blob) for member in t.members if member == level_directory.Member(1900, uid)]
    require(matches == [11], '单位状态页签未唯一登记')


def create(blob, args):
    key, title = (args['statusId'], args['statusName'])
    kind = args['effect']
    code = {'maxHp': 150001, 'outline': 710002, 'seeThrough': 760002}[kind]
    tabs = sysops._tabs(blob)
    root = gil.parse_fields(sysops._payload(blob))
    require(not any((m.member_id == key for t in tabs for m in t.members)), '目标编号已登记')
    require(not any((lib._kind(x) == key for table in (4, 5, 8, 15, 16) for x in lib._rows(root, table))), '状态编号与现有对象冲突')
    require(not any((fetch(r, [(4, 1), 11, 1]).data.decode('utf8') == title for r in lib._rows(root, 15) if get(r, 2).value == 1)), '已存在同名单位状态')
    template, runtime, config = combat_presets.status_template(kind, key, title)
    require(get(template, 1).value == key and get(runtime, 1).value == key, '目标状态标识不符')
    require(fetch(config, [1, 3, 1, 1]).value == code, '目标效果编号变化')
    if kind == 'maxHp':
        require(fetch(config, [1, 1, 5]).value == 5 and fetch(config, [1, 1, 4]).value == 1 and (fetch(config, [1, 3, 1, 2, 5]) == floating(5, 1000)), '生命修正样本变化')
        max_layers = args.get('maxLayers', 5)
        hp = g._number(args.get('maxHpPerLayer', 1000))
        config = assign(config, [1, 1, 5], _v(5, max_layers))
        config = assign(config, [1, 3, 1, 2, 5], floating(5, hp))
    else:
        require(not {'maxHpPerLayer', 'maxLayers'} & args.keys(), '仅最大生命值修正可指定修正量和上限')
    a = assign(template, [1], _v(1, key))
    a = assign(a, [(4, 1), 11, 1], _text(1, title))
    a = assign(a, [(4, 6), 21], config)
    b = assign(assign(runtime, [1], _v(1, key)), [2], _v(2, key))
    if get(b, 3, 1) and get(get(b, 3, 1), 11).data:
        b = assign(b, [(3, 1), 11, 1], _text(1, title))
    b = assign(b, [(3, 6), 21], config)
    root = lib._add(lib._add(root, 15, a), 16, b)
    root = lib._register(root, tabs, 11, (1900, key))
    result = sysops._wrap(gil.encode_fields(root))
    check_tab(result, key)
    actual = gil.parse_fields(sysops._payload(result))
    require(paired(actual, key) == (a, b, config), '状态模板、实例或参数回读失败')
    info = dict(statusId=key, statusName=title, effect=kind, effectCode=code, tabId=11, verifiedTables=[15, 16], attached=False)
    if kind == 'maxHp':
        info.update(maxHpPerLayer=hp, maxLayers=max_layers)
    return (result, info)


def preload(blob, args):
    uid = args['entityId']
    key = args['statusId']
    layers = args['layers']
    root = gil.parse_fields(sysops._payload(blob))
    check_tab(blob, key)
    template, _, config = paired(root, key)
    cap = fetch(config, [1, 1, 5]).value
    require(1 <= layers <= cap, '初始层数超过状态叠加上限')
    hosts = row(root, 5, uid)
    require(get(hosts, 8).value == get(get(hosts, 2), 1).value and 20000000 <= get(hosts, 8).value < 30000000, '默认状态目前仅支持非关联的独立物件')
    current = fetch(hosts, [(7, 14), 24])
    require(not current.data, '该物件已有初始状态，不能覆盖')
    expected = _m(24, _m(1, _m(1, _v(1, 1), _v(2, key)), _v(2, layers)))
    updated = assign(assign(expected, [1, 1, 2], _v(2, key)), [1, 2], _v(2, layers))
    edited = assign(hosts, [(7, 14), 24], updated)
    before = sysops._field(root, 5).children()
    after = lib._table(root, 5, [edited if r == hosts else r for r in before])
    result = sysops._wrap(gil.encode_fields(after))
    actual = gil.parse_fields(sysops._payload(result))
    record = row(actual, 5, uid)
    require(record == edited and fetch(record, [(7, 14), 24, 1, 1, 2]).value == key and (fetch(record, [(7, 14), 24, 1, 2]).value == layers), '默认单位状态回读失败')
    return (result, dict(statusId=key, statusName=fetch(template, [(4, 1), 11, 1]).data.decode('utf8'), entityId=uid, layers=layers, attached=True))
