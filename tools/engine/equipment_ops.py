from __future__ import annotations
from contracts import load, pairs
import gil_container as g
import library_ops as lib
import npc_ops as npc
import system_ops as s
from npc_ops import _v, _m, _num


def _root(data):
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42) and s._field(root, 43).data.startswith(b'7.2.'), '仅支持 7.2 超限')
    return root


def _id(key, kind):
    s._require(type(key) is int and key > 256 + kind << 22 and (key < 257 + kind << 22), f'需要类型 {kind} 的有效自定义 ID')
    return key


def _child(fields, *numbers):
    for n in numbers:
        fields = s._field(fields, n).children()
    return fields


def _component(fields, tag, kind):
    item = s._one((f for f in g._all(fields, tag) if lib._kind(f) == kind), '原生组件')
    s._require(_num(item.children(), 2) == 1, '原生组件已关闭')
    return item


def _read_template(data, key):
    if s.templates.id_type(key) not in (12, 19):
        return s._template(data, key)
    row = s._one((r for r in s.templates.read_templates(data) if r.template_id == key), '装备配置')
    kind, comp = {12: (14, 44), 19: (13, 46)}[row.id_type]
    s._require(row.kind == kind and row.component_kinds.count(comp) == 1 and row.name, '装备配置不符')
    return row


def _body(t, component, tag):
    fields = g.parse_fields(t.entry_bytes)
    return _child(s._one((f for f in g._all(fields, 4) if lib._kind(f) == component), '模板组件').children(), tag, 1)


def _drops(data):
    root = _root(data)
    tabs = s._tabs(data)
    registered = s._get_tab(tabs, 3).members
    out = []
    for member in s._get_tab(tabs, 21).members:
        key = member.member_id
        s._require(member.group == 3300 and registered.count(member) == 1, '掉落物未登记')
        rows = {t: s._one((row for row in lib._rows(root, t) if (lib._kind(row) if t == 4 else lib._ref(row)) == key), '掉落物记录') for t in (4, 5, 8)}
        for t, group in [(5, 200), (8, 400)]:
            s._require(registered.count(s.directory.Member(group, lib._kind(rows[t]))) == 1, '掉落物实例或预览未登记')
        components = [_component(rows[t].children(), 8 if t == 4 else 7, 36) for t in (4, 5, 8)]
        s._require(len({x.data for x in components}) == 1 and _num(rows[4].children(), 9) == 2, '掉落物内容或元件分类不一致')
        payload = _child(components[0].children(), 47, 7, 1)
        item = _num(_child(payload, 1), 2)
        count = _num(payload, 2)
        s._require(_num(_child(payload, 1), 1) == 1 and 0 < count <= _num(_child(_body(_read_template(data, item), 39, 49), 1), 1), '掉落物引用无效')
        block = s._one((p for p in g._all(rows[5].children(), 5) if lib._kind(p) == 1), '名称')
        out.append(dict(prefab=key, preview=lib._kind(rows[8]), id=lib._kind(rows[5]), name=s._field(_child(block.children(), 11), 1).data.decode(), itemId=item, count=count))
    return out


def inspect(data):
    root = _root(data)
    tabs = s._tabs(data)

    def registered(tab, group, key):
        s._require(s._get_tab(tabs, tab).members.count(s.directory.Member(group, key)) == 1, '资产未登记')
    refs = []
    for table, group in ((4, 8), (5, 7)):
        fields = npc._avatar(root, table)[2]
        _component(fields, group, 33)
        ref = _child(_component(fields, group, 34).children(), 45, 1)
        s._require(_num(ref, 1) == 1, '需要引用自定义装备栏')
        refs.append(_id(_num(ref, 2), 19))
    s._require(refs[0] == refs[1], '装备栏引用不一致')
    bag = refs[0]
    registered(27, 3900, bag)
    cell = _child(_body(_read_template(data, bag), 46, 56), 2, 1)
    type_id = _id(_num(_child(cell, 4), 2), 12)
    registered(25, 3500, type_id)
    _body(_read_template(data, type_id), 44, 52)
    items = []
    for t in s.templates.read_templates(data):
        if t.id_type == 8:
            item = _body(t, 39, 49)
            if not g._all(item, 5):
                continue
            registered(19, 3100, t.template_id)
            s._require(_num(item, 5) == 1 and _num(_child(item, 1), 1) == 1 and (_num(_child(item, 11, 3), 2) == type_id), '装备类型或数量不符')
            items.append(dict(id=t.template_id, name=t.name))
    return dict(typeId=type_id, bagId=bag, slot=s._field(cell, 5).data.decode(), items=items, drops=_drops(data), runtimeVerified=False)


def inspect_optional(data):
    try:
        if not any((t.id_type == 19 for t in s.templates.read_templates(data))):
            return []
        return [inspect(data)]
    except (ValueError, TypeError, IndexError, KeyError):
        return [dict(unsupportedShape=True, runtimeVerified=False)]
