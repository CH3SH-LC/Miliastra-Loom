from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import hashlib
import gil_container as g
import system_ops as sysops
OPS = {'template.attachBackpack': {'description': '给超限关原有的默认角色元件与同步角色记录安装空背包。需要关内已有标准背包模板。不会替换或扩容已有背包，不改变玩家槽或职业。', 'required': ['avatarId', 'bagId'], 'optional': []}}
_BAG_SHA = '4563a4f1f01311ecf295ee06f6711aa3c60413a5460fe5d3218ec6457e85e648'
_AVATAR = 1090519041
_BAG = 1119879169
_BEHAVIOUR = [22, 18, 1, 3, 6, 14, 21, 32]


def _v(n, value):
    return g.Field(n, g.WIRE_VARINT, value=value)


def _m(n, *parts):
    return g.Field(n, g.WIRE_LENGTH, data=g.encode_fields(parts))


def _num(parts, n):
    return sysops._field(parts, n, g.WIRE_VARINT).value


def _avatar(root, table):
    rows = sysops._field(root, table).children()
    record = sysops._one((r for r in rows if r.number == 1 and _num(r.children(), 1) == _AVATAR), f'根 {table} 的默认角色')
    parts = record.children()
    if table == 4:
        ok = _num(parts, 2) == 1000001
    else:
        ok = _num(parts, 8) == 1000001 and _num(sysops._field(parts, 2).children(), 1) == _AVATAR
    sysops._require(ok, '角色类型或模板引用不符')
    return (rows, record, parts)


def _bag(data, op):
    avatar = sysops._uint(op['avatarId'], '角色元件')
    bag = sysops._uint(op['bagId'], '背包模板')
    sysops._require((avatar, bag) == (_AVATAR, _BAG), '仅支持默认角色元件与默认背包模板')
    entry = sysops._template(data, bag)
    sysops._require(hashlib.sha256(entry.entry_bytes).hexdigest() == _BAG_SHA, '默认背包模板与样本不符')
    original = g.parse_fields(sysops._payload(data))
    root = original.copy()
    for table, group in ((4, 8), (5, 7)):
        rows, record, parts = _avatar(original, table)
        behaviour = g._all(parts, group)
        kinds = [_num(f.children(), 1) for f in behaviour]
        sysops._require(33 not in kinds, '角色已有背包组件，不能覆盖')
        sysops._require(kinds == _BEHAVIOUR, '未识别的角色组件布局')
        field = _m(group, _v(1, 33), _v(2, 1), _m(44, _m(1, _v(1, 1), _v(2, bag)), _m(3)))
        parts.insert(parts.index(behaviour[-1]) + 1, field)
        rows[rows.index(record)] = replace(record, data=g.encode_fields(parts))
        old = sysops._field(root, table)
        root[root.index(old)] = replace(old, data=g.encode_fields(rows))
    result = sysops._wrap(g.encode_fields(root))
    after = g.parse_fields(sysops._payload(result))
    for table, group in ((4, 8), (5, 7)):
        _, _, parts = _avatar(after, table)
        wrapper = g._all(parts, group)[-1].children()
        config = sysops._field(sysops._field(wrapper, 44).children(), 1).children()
        sysops._require((_num(wrapper, 1), _num(config, 1), _num(config, 2)) == (33, 1, bag), '背包组件同步读回失败')
    return (result, {'avatarId': avatar, 'bagId': bag, 'componentKind': 33, 'runtimeVerified': False})


def apply(data, op):
    name = op.get('op')
    if name not in OPS or set(op) != {'op', *OPS[name]['required']}:
        raise ValueError('道具或背包参数不完整或出现未知字段')
    if g._all(g.parse_fields(sysops._payload(data)), 42):
        raise ValueError('背包任务工具仅接受超限关卡')
    return _bag(data, op)
