from __future__ import annotations
from contracts import load, pairs
from graph_ops import _m, _v, _text, _string, _number
import gil_container as gil
import library_ops as lib
import system_ops as sysops
from combat_vehicle import require, get, fetch, assign, floating


def vector(field, values):
    return _m(field, *(floating(i, v) for i, v in enumerate(values, 1) if v))


def battle_effect(data, args):
    root = gil.parse_fields(sysops._payload(data))
    uid = args['entityId']
    rows = sysops._field(root, 5).children()
    matches = [x for x in rows if x.number == 1 and lib._kind(x) == uid]
    require(len(matches) == 1, '目标物件不存在或不唯一')
    row = matches[0]
    require(get(row, 8).value == get(get(row, 2), 1).value, '只接受无关联元件的独立动态物件')
    path = [(7, 18), 28, 9]
    existing = fetch(row, path)
    require(_string(existing.children(), 503) == '受击特效', '目标缺少受击特效槽')
    inputs = {1: _v(1, args['assetId']), 2: _text(2, args['socket']), 5: vector(5, args['offset']), 7: floating(7, args['scale'])}
    for key in inputs:
        require(len(gil._all(existing.children(), key)) <= 1, '受击效果参数不唯一')
    updated = [v for v in existing.children() if v.number not in inputs]
    updated.extend(inputs.values())
    edited = assign(row, path, _m(9, *sorted(updated, key=lambda f: f.number)))
    after = lib._table(root, 5, [edited if r == row else r for r in rows])
    blob = sysops._wrap(gil.encode_fields(after))
    newroot = gil.parse_fields(sysops._payload(blob))
    lifted = next((x for x in lib._rows(newroot, 5) if lib._kind(x) == uid))
    check = fetch(lifted, path)
    require(lifted == edited and all((get(check, k) == v for k, v in inputs.items())), '受击特效回读不同')
    require(fetch(lifted, [(7, 18), 28, 10]) == fetch(row, [(7, 18), 28, 10]), '不应修改击倒效果')
    return (blob, dict(entityId=uid, slot='受击特效', assetId=get(check, 1).value, socket=get(check, 2).data.decode('utf-8'), offset=[_number(v) for v in args['offset']], scale=_number(args['scale'])))
