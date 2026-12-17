from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import re
import career_ops as c
import gil_container as g
import skill_ops
import system_ops as s
import template_edit as templates
ACTION = 'career.bindGround'
_PC_SKILLS = {1: 'E', 2: 'Q', 3: 'R', 4: 'T'}
OPS = {'career.bindGround': {'description': '把本关角色自定义技能配置为职业地面普通攻击和技能 1，可加 skill2Id 配置地面技能 2。只支持 7.2 '
                                      '已核对的空槽。保留其他职业设置，既有技能和动画不变。PC 默认输入为鼠标左键、E 和 Q。技能 2 '
                                      '根据职业槽位枚举扩展，需实机核对。',
                       'required': ['careerId', 'attackId', 'skill1Id'],
                       'optional': ['skill2Id']}}


def _body(career):
    comp = c._block(career.children(), 4, 25)
    return s._field(s._field(comp.children(), 34).children(), 1).children()


def _typed(value, label, kind):
    ident = s._uint(value, label)
    s._require(templates.id_type(ident) == kind, label + ' 的配置 ID 类型不符')
    return ident


def _reference(group):
    if not g._all(group, 2):
        return None
    return _typed(c._num(group, 2), '技能', skill_ops.KIND)


def _describe(career, skills):
    fields = _body(career)
    ident = _typed(c._num(career.children(), 1), '职业', 4)
    attack = _reference(s._field(fields, 2).children())
    entries = {}
    for row in g._all(fields, 4):
        key = c._num(row.children(), 1)
        s._require(key not in entries, '地面技能槽序号重复')
        entries[key] = _reference(row.children())
    first = entries.get(1)
    pc = {'leftMouse': attack}
    pc.update(((_PC_SKILLS[key], value) for key, value in entries.items() if key in _PC_SKILLS))
    matches = attack is not None and first is not None and (entries == {1: first, 4: None}) and (g._all(fields, 1) == [_number(1, 1)]) and (g._all(fields, 3) == [_number(3, 1)])
    info = dict(careerId=ident, attackId=attack, skill1Id=first, groundSlotKeys=list(entries), defaultPcGroundIds=pc, matchesTeachingGroundLayout=matches, runtimeVerified=False)
    checks = [('attack', attack), ('skill1', first)]
    if 2 in entries:
        info['skill2Id'] = entries[2]
        checks.append(('skill2', entries[2]))
    for prefix, key in checks:
        item = skills.get(key, {})
        info[prefix + 'Name'] = item.get('name')
        info[prefix + 'MatchingPair'] = item.get('matchingPair')
        info[prefix + 'BlankTimeline'] = item.get('matchesBlankTimeline')
    return info


def inspect(data):
    root = g.parse_fields(s._payload(data))
    if g._all(root, 42) or not g._all(root, 15):
        return []
    skills = {item['id']: item for item in skill_ops.inspect(data)}
    rows = []
    for row in g._all(s._field(root, 15).children(), 1):
        kind = g._first(row.children(), 2)
        if kind and kind.value == 4:
            try:
                rows.append(_describe(row, skills))
            except ValueError as exc:
                key = g._first(row.children(), 1)
                rows.append(dict(careerId=key.value if key else None, unsupportedShape=True, diagnostic=str(exc), runtimeVerified=False))
    return rows


def _number(tag, value):
    return g.Field(tag, g.WIRE_VARINT, value=value)


def _entry(*fields):
    return g.Field(4, g.WIRE_LENGTH, data=g.encode_fields(fields))


def _bind(msg, attack, first, second=None):
    rows = msg.children()
    default = s._field(rows, 2)
    s._require(c._num(rows, 1) == 1 and (not default.data) and (not g._all(rows, 3)) and (not g._all(rows, 4)) and (not s._field(rows, 8).data) and (not s._field(rows, 12).data), '职业已有技能或不符合 7.2 空槽结构，拒绝覆盖')
    i = rows.index(default)
    rows[i:i + 1] = [replace(default, data=g.encode_fields([_number(2, attack)])), _number(3, 1), _entry(_number(1, 1), _number(2, first)), *([_entry(_number(1, 2), _number(2, second))] if second is not None else []), _entry(_number(1, 4))]
    return replace(msg, data=g.encode_fields(rows))


def apply(data, op):
    required = {'op', *OPS[ACTION]['required']}
    s._require(op.get('op') == ACTION and required <= set(op) <= required | {'skill2Id'}, '职业技能槽参数不符')
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42), '地面职业技能只支持超限模式')
    version = s._field(s._field(root, 29).children(), 1).data
    s._require(re.fullmatch(b'CNRELWin7\\.2\\.[0-9]+', version), '未核验的编辑器版本')
    ident = _typed(op['careerId'], '职业', 4)
    attack = _typed(op['attackId'], '普通攻击', skill_ops.KIND)
    first = _typed(op['skill1Id'], '技能 1', skill_ops.KIND)
    second = _typed(op['skill2Id'], '技能 2', skill_ops.KIND) if 'skill2Id' in op else None
    roles = [attack, first] + ([second] if second is not None else [])
    s._require(len(set(roles)) == len(roles), '每个地面槽都需要独立的技能 ID')
    career = c._career(root, ident)
    records = templates.read_templates(data)
    tabs = s._tabs(data)
    for key in roles:
        item = s._one((r for r in records if r.template_id == key), '本关角色技能')
        skill_ops._describe(root, tabs, item)
    changed = c._edit(career, [(4, 25), 34, 1], lambda msg: _bind(msg, attack, first, second))
    table = c._table(root, 15, lambda row: changed if row == career else row)
    output = s._wrap(g.encode_fields(table))
    check = g.parse_fields(s._payload(output))
    s._require(check == table, '职业地面技能写入回读不一致')
    actual = s._one((r for r in inspect(output) if r['careerId'] == ident), '目标职业技能')
    pc = {'leftMouse': attack, 'E': first, 'T': None}
    if second is not None:
        pc['Q'] = second
    s._require(actual.get('attackId') == attack and actual.get('skill1Id') == first and (actual.get('matchesTeachingGroundLayout') if second is None else actual.get('skill2Id') == second and actual.get('skill2MatchingPair') and (actual.get('groundSlotKeys') == [1, 2, 4])) and (actual.get('defaultPcGroundIds') == pc) and actual.get('attackMatchingPair') and actual.get('skill1MatchingPair'), '职业引用与原生技能配对记录不一致')
    return (output, actual)
