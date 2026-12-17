from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import math
import struct
import entity_component_copy as components
import entity_geometry as eg
import gil_container as g
import system_ops as system
import world_ops as world
from launch_ops import _int as i, _float as f, _msg as m, _text as t
ABILITY = 'entity.ability'
OPS = {'entity.ability': {'description': '在超限动态物件的空能力单元组填入直接攻击 attack 或恢复生命 heal。amount 为伤害增量或恢复量。关联物件图 303 或 '
                                   '583 通过名称调用，不自动释放。',
                    'required': ['entityId', 'kind', 'name', 'amount'],
                    'optional': []},
 'entity.triggerBox': {'description': '在超限动态物件上添加初始激活的长方体碰撞触发器 1。size 为三轴尺寸，center 为相对中心。由物件图 92、91 '
                                      '处理进入与离开。',
                       'required': ['entityId', 'size', 'center'],
                       'optional': []}}
EMPTY = m(5, i(1, 14), m(23, m(1, t(3, 'MPActionGroup'))))


def _check(test, reason):
    if not test:
        raise ValueError(reason)


def _ability(kind, name, amount, label='MPActionGroup'):
    timing = m(7, f(1, 1.0), i(3, 3200))
    if kind == 'attack':
        payload = m(12, t(1, 'GI_RootNode'), m(2), m(3), m(4, f(2, 1.0), f(3, amount), i(4, 1300), i(6, 2201), i(7, 2303)), m(5, i(1, 191), i(3, 2501), f(5, 1.0), m(6), m(7), i(10, 2)), i(6, 3000), timing)
        code = 2
    elif kind == 'heal':
        payload = m(18, f(1, amount), i(3, 1), timing)
        code = 24
    else:
        raise ValueError('能力单元只支持 attack 或 heal')
    ability = m(1, i(2, code), t(4, name), payload)
    return m(5, i(1, 14), m(23, m(1, ability, t(3, label))))


def _box(size, center):

    def vector(tag, values):
        return m(tag, *(f(n, value) for n, value in enumerate(values, 1) if value))
    body = m(11, vector(1, center), vector(2, size), m(3))
    area = m(4, body, t(502, '区域1'), i(503, 1))
    filters = g.Field(503, g.WIRE_LENGTH, data=bytes([0, 1, 2]))
    entry = m(1, i(1, 1), i(2, 1), area, t(502, '触发器 序号:1'), filters)
    return m(7, i(1, 5), i(2, 1), m(15, entry))


def _one(items, number):
    item, = g._all(items, number)
    return item


def _float(item):
    _check(item.wire_type == g.WIRE_32BIT, '浮点参数格式不明')
    return struct.unpack('<f', struct.pack('<I', item.value))[0]


def _path(item, *keys):
    for key in keys:
        item = _one(item.children(), key)
    return item


def _read_ability(field):
    grouping = _path(field, 23, 1)
    label = _path(grouping, 3).text()
    row = _path(grouping, 1)
    kind = {2: 'attack', 24: 'heal'}[_path(row, 2).value]
    name = _path(row, 4).text()
    amount = _float(_path(row, 12, 4, 3) if kind == 'attack' else _path(row, 18, 1))
    _check(label in ('MPActionGroup', '能力单元') and math.isfinite(amount) and (field == _ability(kind, name, amount, label)), '能力单元格式未知')
    return dict(kind=kind, name=name, amount=amount, node=303 if kind == 'attack' else 583)


def _read_box(field):
    cuboid = _path(field, 15, 1, 4, 11)

    def vec(k):
        inner = _path(cuboid, k).children()
        return [_float(_one(inner, n)) if g._all(inner, n) else 0.0 for n in (1, 2, 3)]
    size, center = (vec(2), vec(1))
    _check(all((math.isfinite(v) for v in size + center)) and min(size) > 0 and (field == _box(size, center)), '碰撞触发器格式未知')
    return dict(index=1, shape='box', size=size, center=center, enter=92, leave=91)


def inspect_entity(obj):
    result = {}
    for group, kind, key, reader in ((5, 14, 'abilityUnit', _read_ability), (7, 5, 'triggerBox', _read_box)):
        try:
            pos, = components.wrapper_indices(obj.fields, group, kind)
            field = obj.fields[pos]
            if field != EMPTY:
                result[key] = reader(field)
        except (ValueError, IndexError, KeyError, TypeError, UnicodeError):
            continue
    return result


def inspect(data):
    if g._all(g.parse_fields(system._payload(data)), 42):
        return []
    rows = []
    for obj in eg.read_entity_records_blob(data):
        entry = inspect_entity(obj)
        if entry:
            rows.append(dict(entityId=obj.entity_id, runtimeVerified=False, **entry))
    return rows


def _bounded(value, lower, upper):
    return type(value) in (int, float) and lower <= value <= upper and math.isfinite(value)


def _component(op):
    if op['op'] == ABILITY:
        name = op['name']
        _check(type(name) == str and name.strip() and name.isprintable() and (len(name.encode('utf-16-le')) <= 32), '能力单元名称需为 1 至 16 个可见字符')
        _check(_bounded(op['amount'], 0.01, 100000.0), '能力数值越界')
        return _ability(op['kind'], name, op['amount'])
    for key, lo, hi in (('size', 0.1, 30), ('center', -30, 30)):
        vec = op[key]
        _check(type(vec) is list and len(vec) == 3 and all((_bounded(v, lo, hi) for v in vec)), '触发盒参数无效')
    return _box(op['size'], op['center'])


def apply(data, op):
    key = op.get('op')
    _check(key in OPS and set(op) == {'op', *OPS[key]['required']}, '能力单元或碰撞触发器参数不符')
    comp = _component(op)
    fields = g.parse_fields(system._payload(data))
    _check(not g._all(fields, 42) and _path(_one(fields, 29), 1).data.startswith(b'CNRELWin7.2.'), '需要 7.2 超限关卡')
    items = eg.read_entity_records_blob(data)
    records = {obj.entity_id: obj for obj in items}
    _check(len(records) == len(items), '实体编号重复')
    obj = world._object(records, op['entityId'])
    _check(bool(g._all(obj.fields, 7)) and (not g._all(obj.component(5, 1).payload.children(), 2)), '仅支持动态物件')
    table = _one(fields, 5)
    rows = table.children()
    matches = [j for j, item in enumerate(rows) if item.number == 1 and _one(item.children(), 1).value == obj.entity_id]
    _check(len(matches) == 1, '实体缺失或冲突')
    pos = matches[0]
    row = rows[pos]
    updated = row.children()
    if key == ABILITY:
        indexes = components.wrapper_indices(updated, 5, 14)
        _check(len(indexes) == 1 and updated[indexes[0]] == EMPTY, '能力单元已有内容或结构不符')
        updated[indexes[0]] = comp
    else:
        _check(not components.wrapper_indices(updated, 7, 5), '物件已有触发器')
        updated.insert(components.group_indices(updated, 7)[-1] + 1, comp)
    rows[pos] = replace(row, data=g.encode_fields(updated))
    fields[fields.index(table)] = replace(table, data=g.encode_fields(rows))
    output = system._wrap(g.encode_fields(fields))
    after = eg.read_entity_records_blob(output)
    _check([o.entity_id for o in items] == [o.entity_id for o in after] and all((o.fields == (updated if o.entity_id == obj.entity_id else records[o.entity_id].fields) for o in after)), '能力单元或触发器写入超出目标')
    result = inspect_entity(next((o for o in after if o.entity_id == obj.entity_id)))
    _check(('abilityUnit' if key == ABILITY else 'triggerBox') in result, '新组件读回失败')
    return (output, dict(entityId=obj.entity_id, runtimeVerified=False, **result))
