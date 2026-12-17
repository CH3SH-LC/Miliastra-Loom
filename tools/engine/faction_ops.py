from __future__ import annotations
from contracts import load, pairs
import creature_ops as creatures
import gil_container as g
import system_ops as s
from ui_ops import _int, _msg, _sub
ACTION = 'creature.faction'
OPS = {'creature.faction': {'description': '给 7.2 超限水灵或火灵的原生阵营组件填写玩家阵营 1。仅适用于跟随默认阵营的实例，不更改阵营表、原有技能和行为。读回 faction 为空表示继承，实际索敌仍须试玩。', 'required': ['id', 'faction'], 'optional': []}}


def _describe(row):
    data = row.children()
    ident = creatures._numeric(data, 1)
    body = creatures._value(data, 6, 6, 16)
    return {'id': ident, 'faction': creatures._numeric(body, 1) if g._all(body, 1) else None}


def inspect(data):
    root = g.parse_fields(s._payload(data))
    if g._all(root, 42):
        return []
    result = []
    for table in g._all(root, 8):
        for row in g._all(table.children(), 1):
            try:
                result.append(_describe(row))
            except ValueError:
                continue
    return result


def apply(data, op):
    s._require(op.get('op') == ACTION and set(op) == {'op', 'id', 'faction'}, '阵营参数不完整')
    ident = s._uint(op['id'], '造物 GUID')
    s._require(type(op['faction']) is int and op['faction'] == 1, '仅支持玩家阵营 1')
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42) and s._field(root, 43).data.startswith(b'7.2.'), '仅支持 7.2 超限关卡')
    groups = s._field(s._field(root, 11).children(), 2).children()
    group = s._one((e for e in g._all(groups, 1) if creatures._numeric(e.children(), 2) == 1), '玩家阵营 1')
    s._require(s._field(group.children(), 11).data == b'\x00' and s._field(group.children(), 4).data, '阵营 1 必须包含玩家并且是默认玩家阵营')
    table = s._field(root, 8)
    rows = table.children()
    row = s._one((r for r in g._all(rows, 1) if creatures._numeric(r.children(), 1) == ident), '造物实例')
    actor = creatures._attributes(row)
    tag = actor['template']
    s._require(tag in (30002006, 30002007) and tag == actor['sourceTemplate'] and (actor['model'] == creatures._MODELS[tag]), '需要已核对的水灵或火灵基础造物')
    s._require(not creatures._value(row.children(), 6, 6, 16), '原有阵营配置非空，拒绝覆盖')
    fields = creatures._rewrite(row.children(), 6, 6, 16, lambda _: [_int(1, 1)])
    rows = _sub(rows, row, _msg(1, *fields))
    output = s._wrap(g.encode_fields(_sub(root, table, _msg(8, *rows))))
    result = s._one((entry for entry in inspect(output) if entry['id'] == ident), '阵营读回')
    s._require(result['faction'] == 1 and creatures.inspect(data) == creatures.inspect(output), '阵营或造物属性读回异常')
    return (output, result)
