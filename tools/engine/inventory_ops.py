from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import hashlib
import gil_container as g
import npc_ops as npc
import shop_ops as shop
import system_ops as s
import template_edit as te
from shop_ops import _v, _m, _amount, _wallet
OPS = {'entity.attachChest': {'description': '给动态物件添加独立背包与初始货币，可先配交互选项。用 691 读箱内货币，688 增减。背包组件不会自动开箱。需要本关货币模板。',
                        'required': ['entityId', 'currency', 'amount'],
                        'optional': []},
 'template.bagCapacity': {'description': '在超限原始背包模板上设置起始格数。先安装角色背包，所有引用同模板的背包均会采用此初值。试玩保守范围 1–20，运行时可用 '
                                         '685 增加角色容量。',
                          'required': ['id', 'slots'],
                          'optional': []}}


def _change(data, target, body):
    root = g.parse_fields(s._payload(data))
    section = s._field(root, 15)
    rows = section.children()
    row = s._one((r for r in g._all(rows, 1) if r.data == target.entry_bytes), '目标记录')
    rows[rows.index(row)] = replace(row, data=body)
    root[root.index(section)] = _m(15, *rows)
    output = s._wrap(g.encode_fields(root))
    s._require(s._template(output, target.template_id).entry_bytes == body, '记录读回失败')
    return output


def _bag_body(name, slots):
    config = _m(4, _v(1, 42), _m(55, _m(1, _v(1, slots), _m(3, _v(3, 4350), _m(4)))))
    return te.build_entry(npc._BAG, kind=12, name=name, blocks=(config,))


def _resize(data, op):
    ident = s._uint(op['id'], '背包模板')
    slots = s._uint(op['slots'], '格数')
    s._require(ident == npc._BAG and slots <= 20, '仅支持默认背包模板与 1–20 格')
    bag = s._template(data, ident)
    s._require(hashlib.sha256(bag.entry_bytes).hexdigest() == npc._BAG_SHA and bag.entry_bytes == _bag_body(bag.name, 10), '背包模板并非原始默认值')
    root = g.parse_fields(s._payload(data))
    for table, group in ((4, 8), (5, 7)):
        entry = shop._bag_component(root, table, group)[-1]
        s._require(entry == _wallet(group), '须先安装空角色背包')
    output = _change(data, bag, _bag_body(bag.name, slots))
    return (output, dict(id=ident, slots=slots, previous=10, runtimeVerified=False))


def _chest(data, op):
    ident = s._uint(op['entityId'], '背包宿主')
    coin = s._uint(op['currency'], '货币')
    amount = s._uint(op['amount'], '初始余额')
    s._require(amount <= 9999, '初始余额超出工具范围')
    shop._check_coin(data, coin)
    before = shop.eg.read_entity_records_blob(data)
    records = {r.entity_id: r for r in before}
    s._require(len(records) == len(before), '场景实体编号重复')
    entity = shop.world._object(records, ident)
    s._require(not shop.copy.wrapper_indices(entity.fields, 7, 33), '已有背包组件，不能再次添加')
    s._require(len(shop.copy.wrapper_indices(entity.fields, 7, 17)) <= 1, '交互选项重复')
    unadorned = replace(entity, components=[c for c in entity.components if (c.group, c.kind) != (7, 17)])
    s._require(not shop.world._static_state(unadorned), '背包只能挂在动态物件上')
    part = _wallet(7, _amount(1, coin, amount))
    result, _ = shop.copy._append_wrapper(data, ident, 7, 33, part)
    after = shop.eg.read_entity_records_blob(result)
    expected = entity.fields.copy()
    expected.insert(shop.copy.group_indices(expected, 7)[-1] + 1, part)
    s._require([r.entity_id for r in before] == [r.entity_id for r in after] and all((r.fields == (expected if r.entity_id == ident else records[r.entity_id].fields) for r in after)), '物件背包读回不符')
    return (result, dict(entityId=ident, componentKind=33, bagId=npc._BAG, currency=coin, amount=amount, runtimeVerified=False))


def inspect(data):
    result = dict(bags=[], valuedItems=[], chests=[], runtimeVerified=False)
    root = g.parse_fields(s._payload(data))
    if g._all(root, 42) or not g._all(root, 15):
        return result
    entries = te.read_templates(data)
    coins = {t.template_id for t in entries if t.kind == 11 and t.id_type == 10}
    for t in entries:
        if t.template_id == npc._BAG and t.kind == 12 and t.name:
            for slots in range(1, 21):
                if t.entry_bytes == _bag_body(t.name, slots):
                    result['bags'].append(dict(id=npc._BAG, slots=slots))
                    break
        if t.kind != 9 or t.id_type != 8 or (not t.name):
            continue
        try:
            part = s._one((p for p in g._all(t.fields, 4) if npc._num(p.children(), 1) == 39), '道具')
            args = part.children()
            for k in (49, 1, 1, 2):
                args = s._field(args, k).children()
            amount = npc._num(args, 2)
            currency = npc._num(s._field(args, 1).children(), 2)
            if currency in coins and 1 <= amount <= 9999:
                result['valuedItems'].append(dict(id=t.template_id, name=t.name, currency=currency, price=amount))
        except (ValueError, TypeError):
            continue
    if not result['bags']:
        return result
    for obj in shop.eg.read_entity_records_blob(data):
        if not shop.world._is_object(obj):
            continue
        wrappers = shop.copy.wrapper_indices(obj.fields, 7, 33)
        if len(wrappers) != 1:
            continue
        part = obj.fields[wrappers[0]]
        try:
            args = part.children()
            for k in (44, 3, 1):
                args = s._field(args, k).children()
            amount = npc._num(args, 2)
            currency = npc._num(s._field(args, 1).children(), 2)
            if currency in coins and 1 <= amount <= 9999 and (part == _wallet(7, _amount(1, currency, amount))):
                result['chests'].append(dict(entityId=obj.entity_id, currency=currency, amount=amount, bagId=npc._BAG, componentKind=33))
        except (ValueError, TypeError):
            continue
    return result


def apply(data, op):
    key = op.get('op')
    s._require(key in OPS and set(op) == {'op', *OPS[key]['required']}, '道具参数不完整或含未知参数')
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42), '仅支持超限模式')
    s._require(s._field(s._field(root, 29).children(), 1).data.startswith(b'CNRELWin7.2.'), '仅已核验 7.2')
    return {'template.bagCapacity': _resize, 'entity.attachChest': _chest}[key](data, op)
