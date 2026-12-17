from __future__ import annotations
from contracts import load, pairs
from hashlib import sha256
import field15_edit
import gil_container as g
import level_directory as directory
import skill_ops
import system_ops as s
import template_edit
from ui_ops import _msg, _sub
ACTION = 'skill.recoverDraft'
OPS = {'skill.recoverDraft': {'description': '从同一超限关卡的已核验副本恢复一项编辑器原生技能草稿。原样保留 '
                                       'ID、配对记录与页签。仅支持已知不引用外部动作的空白配置。不会恢复旧界面、场景节点图或其他预设。',
                        'required': ['sourceFile', 'sourceSha256', 'id'],
                        'optional': []}}
_PLAIN = {'21': 'e59601f018fd9e0c2944174a38969bb41361649e82fbe7f65dbb3392baeadda2', '35': skill_ops.EMPTY_TRACKS_SHA256, '36': '30786e70e2d25cba382cd82ac3aa6e1bfe6ba55545bdef188c63df85e722c723'}


def _assert_level(blob):
    level = g.parse_level(s._payload(blob))
    s._require(not g._all(level.raw, 42), '只支持超限模式')
    for n in (4, 5, 6, 9, 10, 11, 14, 15, 16):
        s._field(level.raw, n)
    return level


def _checked_source(op):
    import engine
    path = engine.project_path(op['sourceFile'], '.gil')
    data = path.read_bytes()
    s._require(sha256(data).hexdigest() == op['sourceSha256'].lower(), '源技能副本与核验版本不一致')
    engine._check(path, path, None)
    source = _assert_level(data)
    s._require(data == path.read_bytes(), '检查期间源副本已变化')
    return (source, data)


def apply(data, op):
    s._require(op.get('op') == ACTION and set(op) == {'op', *OPS[ACTION]['required']}, '技能恢复参数不完整')
    source, donor = _checked_source(op)
    current = _assert_level(data)
    s._require(data != donor and 1073741824 < source.level_id < 1077936128, '需要同一关卡的有效独立旧版')
    s._require(s._field(current.raw, 43).data == s._field(source.raw, 43).data, '技能草稿来源与目标版本不同')
    s._require(current.level_id == source.level_id, '技能草稿只能从同一关卡的旧版恢复')
    ident = s._uint(op['id'], '技能 ID')
    s._require(1098907648 < ident < 1103101952, '需要有效的角色技能编号')
    source_tabs, tabs = (s._tabs(donor), s._tabs(data))
    row = s._one((r for r in template_edit.read_templates(donor) if r.template_id == ident), '来源技能')
    parts, pair, tab = skill_ops._parts(source.raw, source_tabs, row)
    detail = skill_ops._describe(source.raw, source_tabs, row)
    name = s._field(parts[1].children(), 11).children()
    s._require([f.number for f in row.fields] == [1, 2, 4, 4, 4, 4] and [f.number for f in pair.children()] == [1, 2, 3, 3, 3, 3] and (pair.children()[2].data == b'\x08\x01Z\x00') and ([f.number for f in parts[1].children()] == [1, 11]) and (len(name) == 1) and (s._field(name, 1).data == row.name.encode('utf8')) and (detail['componentKinds'] == [1, 21, 35, 36]) and all((detail['componentHashes'][k] == v for k, v in _PLAIN.items())), '技能参数或轨道包含未经核验的数据，拒绝丢失依赖')
    target = s._get_tab(tabs, tab.entry_id)
    member = directory.Member(skill_ops.GROUP, ident)
    s._require(not any((member in t.members for t in tabs)) and g.write_varint(ident) not in data, '目标关卡已经引用此技能 ID')
    s._require(tab.entry_id == 12 and all((m.group == skill_ops.GROUP for m in target.members)), '目标页签类型不匹配')
    member_field = s._one((p for p in g._all(s._field(tab.raw, 3).children(), 5) if skill_ops._integer(p.children(), 1) == member.group and skill_ops._integer(p.children(), 2) == ident), '源页签成员')
    s._require(len(member_field.children()) == 2, '未知技能目录附加项')
    result = _insert(data, ident, row.entry_bytes, pair, tabs, target, member, member_field)
    actual = s._one((r for r in skill_ops.inspect(result) if r['id'] == ident), '回读技能')
    s._require(actual == detail, '技能恢复后与源记录不同')
    _checked_source(op)
    return (result, actual)


def _insert(data, ident, entry, pair, tabs, target, member, member_field):
    added = field15_edit.append_record(data, ident, entry=entry).blob
    root = g.parse_fields(s._payload(added))
    secondary = s._field(root, 16)
    root = _sub(root, secondary, _msg(16, *secondary.children(), pair))
    result = s._wrap(g.encode_fields(root))
    rows = s._field(root, 6).children()
    rows[target.index] = s._tab_body(target, [*s._field(target.raw, 3).children(), member_field])
    result, after = s._tab_write(result, tabs, rows)
    s._require(s._get_tab(after, target.entry_id).members == target.members + [member], '页签登记不一致')
    return result
