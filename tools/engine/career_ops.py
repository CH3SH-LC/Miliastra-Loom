from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import struct
import gil_container as g
from system_ops import _field, _float, _one, _payload, _require, _uint, _wrap
OPS = {'player.preset': {'description': '超限玩家模板与其玩家实例同步设置初始职业、出生等级、复苏时间或生命比例。只改指定字段，不触发升级。',
                   'required': ['playerTemplateId'],
                   'optional': ['careerId', 'startingLevel', 'reviveSeconds', 'reviveHpPercent']},
 'career.experience': {'description': '修改超限职业已有经验表的指定等级，列表按当前级别匹配。保留原等级上限，不向玩家发经验。',
                       'required': ['careerId', 'costs'],
                       'optional': []}}


def _num(fields, number):
    return _field(fields, number, g.WIRE_VARINT).value


def _single(parts, key):
    return struct.unpack('<f', struct.pack('<I', _field(parts, key, g.WIRE_32BIT).value))[0]


def _block(msg, group, kind):
    return _one((p for p in g._all(msg, group) if _num(p.children(), 1) == kind), f'组件 {group} / {kind}')


def _edit(msg, path, fn):
    if not path:
        return fn(msg)
    fields = msg.children()
    key, *rest = path
    field = _block(fields, *key) if isinstance(key, tuple) else _field(fields, key)
    raw = g.encode_fields([_edit(p, rest, fn) if p is field else p for p in fields])
    return replace(msg, data=raw)


def _replace(fields, changes):
    return [changes.get(id(f), f) for f in fields]


def _table(root, index, fn):
    field = _field(root, index)
    rows = field.children()
    converted = [fn(row) if row.number == 1 else row for row in rows]
    return _replace(root, {id(field): replace(field, data=g.encode_fields(converted))})


def _record(root, index, ident):
    return _one((row for row in g._all(_field(root, index).children(), 1) if _num(row.children(), 1) == ident), f'根 {index} 中的 {ident}')


def _career(root, ident):
    record = _record(root, 15, _uint(ident, 'careerId'))
    _require(_num(record.children(), 2) == 4, '需要本关卡内已有的职业 ID')
    return record


def _preset_parts(row, group):
    fields = row.children()
    basic = _field(_block(fields, group, 3).children(), 12).children()
    revive = _field(_block(fields, group, 5).children(), 14).children()
    return dict(careerId=_num(basic, 5), startingLevel=_num(basic, 6), reviveSeconds=_single(revive, 2), reviveHpPercent=_single(revive, 3))


def _instances(root, ident):
    for row in g._all(_field(root, 5).children(), 1):
        fields = row.children()
        tag = g._first(fields, 8)
        if tag is None or tag.value != 1000000:
            continue
        if _num(_field(fields, 2).children(), 1) == ident:
            yield row


def _player(root, ident):
    row = _record(root, 4, _uint(ident, 'playerTemplateId'))
    _require(_num(row.children(), 2) == 1000000, '需要玩家模板，不能引用角色模板或物件')
    config = _preset_parts(row, 6)
    copies = list(_instances(root, ident))
    ids = [_num(o.children(), 1) for o in copies]
    _require(len(set(ids)) == len(ids), '玩家实例编号重复')
    differences = [i for i, o in zip(ids, copies) if _preset_parts(o, 5) != config]
    return dict(playerTemplateId=ident, **config, instances=ids, differingInstances=differences)


def _experience_rows(career):
    block = _block(career.children(), 4, 9)
    return _field(_field(block.children(), 17).children(), 1).children()


def _experience(career):
    rows = _experience_rows(career)
    top = _num(rows, 2)
    costs = [(_num(e.children(), 1), _num(e.children(), 2)) for e in g._all(rows, 6)]
    _require(len(costs) == len(dict(costs)), '同一级存在多笔经验配置')
    return dict(initialLevel=_num(rows, 1), maxLevel=top, costs=dict(costs))


def _summary(career):
    result = _experience(career)
    entries = result.pop('costs')
    segments = []
    for level, experience in sorted(entries.items()):
        if segments and segments[-1]['last'] + 1 == level and (segments[-1]['experience'] == experience):
            segments[-1]['last'] = level
        else:
            segments.append(dict(first=level, last=level, experience=experience))
    return dict(careerId=_num(career.children(), 1), **result, experienceBands=segments)


def _preset(root, op):
    ident = op['playerTemplateId']
    current = _player(root, ident)
    _require(current['instances'] and (not current['differingInstances']), '玩家模板与实例存在差异，拒绝抹掉单独配置')
    updated = {key: op[key] for key in OPS['player.preset']['optional'] if key in op}
    _require(updated, '至少提供一个玩家预设字段')
    career = _career(root, updated.get('careerId', current['careerId']))
    _require(_uint(updated.get('startingLevel', current['startingLevel']), '出生等级') <= _experience(career)['maxLevel'], '出生等级超过职业等级上限')
    for key in ('reviveSeconds', 'reviveHpPercent'):
        if key in updated:
            value = _float(updated[key], key)
            _require(value > 0 and (key != 'reviveHpPercent' or value <= 100), '当前写入支持正数复苏秒数及大于 0 且不超过 100 的生命比例')
            updated[key] = value
    expected = {**current, **updated}

    def write_fields(msg, columns):
        fields = msg.children()
        changes = {}
        for key, number in columns.items():
            if key in updated:
                value = updated[key]
                if key.startswith('revive'):
                    value = struct.unpack('<I', struct.pack('<f', value))[0]
                part = _field(fields, number, g.WIRE_32BIT if key.startswith('revive') else g.WIRE_VARINT)
                changes[id(part)] = replace(part, value=value)
        return replace(msg, data=g.encode_fields(_replace(fields, changes)))

    def patch(row, group, selected):
        if _num(row.children(), 1) not in selected:
            return row
        basic = _edit(row, [(group, 3), 12], lambda msg: write_fields(msg, {'careerId': 5, 'startingLevel': 6}))
        return _edit(basic, [(group, 5), 14], lambda msg: write_fields(msg, {'reviveSeconds': 2, 'reviveHpPercent': 3}))
    root = _table(root, 4, lambda row: patch(row, 6, [ident]))
    root = _table(root, 5, lambda row: patch(row, 5, current['instances']))
    out = _wrap(g.encode_fields(root))
    actual = _player(g.parse_fields(_payload(out)), ident)
    _require(actual == expected, '玩家模板或同步实例读回不一致')
    return (out, actual)


def _xp(root, op):
    ident = op['careerId']
    career = _career(root, ident)
    expected = _experience(career)
    costs = expected['costs']
    _require(isinstance(op['costs'], list) and op['costs'], '需要按等级列出的经验配置')
    changes = {}
    for row in op['costs']:
        _require(isinstance(row, dict) and set(row) == {'level', 'experience'}, '每项需要 level 与 experience')
        level = _uint(row['level'], '等级')
        _require(level in costs and level <= expected['maxLevel'] and (level not in changes), '等级必须已存在于原表且不可重复')
        changes[level] = _uint(row['experience'], '升级所需经验')
    costs.update(changes)

    def patch(msg):
        rows = msg.children()
        updates = {}
        for row in g._all(rows, 6):
            fields = row.children()
            level = _num(fields, 1)
            if level in changes:
                part = _field(fields, 2, g.WIRE_VARINT)
                updated = _replace(fields, {id(part): replace(part, value=changes[level])})
                updates[id(row)] = replace(row, data=g.encode_fields(updated))
        return replace(msg, data=g.encode_fields(_replace(rows, updates)))
    root = _table(root, 15, lambda row: _edit(row, [(4, 9), 17, 1], patch) if _num(row.children(), 1) == ident else row)
    out = _wrap(g.encode_fields(root))
    record = _career(g.parse_fields(_payload(out)), ident)
    _require(_experience(record) == expected, '职业经验表读回不一致')
    return (out, _summary(record))


def apply(data, op):
    name = op.get('op')
    _require(name in OPS, '未知的玩家或职业操作')
    command = OPS[name]
    allowed = {'op', *command['required'], *command['optional']}
    _require(set(op) <= allowed and set(command['required']) <= set(op), '玩家或职业操作参数不符')
    root = g.parse_fields(_payload(data))
    _require(not g._all(root, 42), '玩家与职业预设仅用于超限关卡')
    return _preset(root, op) if name == 'player.preset' else _xp(root, op)


def inspect(data):
    root = g.parse_fields(_payload(data))
    result = {'playerPresets': [], 'careerPresets': []}
    if g._all(root, 42):
        return result
    for index, kind, dest in [(4, 1000000, 'playerPresets'), (15, 4, 'careerPresets')]:
        table = g._first(root, index)
        if not table:
            continue
        for row in g._all(table.children(), 1):
            fields = row.children()
            flag = g._first(fields, 2)
            if flag and flag.value == kind:
                try:
                    info = _player(root, _num(fields, 1)) if index == 4 else _summary(row)
                except ValueError:
                    continue
                result[dest].append(info)
    return result
