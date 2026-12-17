from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
from hashlib import sha256
import field15_edit as records
import gil_container as g
import level_directory as directory
import system_ops as s
import template_edit as templates
GROUP = 2800
KIND = 6
EMPTY_TRACKS_SHA256 = '8a2fee4f541e494e5557c5910874a7dab7e15cad4be47ba994c06b093c380a5c'
OPS = {'skill.clone': {'description': '复制当前超限关卡内的原生角色自定义技能，同时登记技能页签与配对记录。保留所有参数、轨道和既有引用。空技能的副本仍为空技能，职业槽位另行绑定。',
                 'required': ['sourceId', 'id', 'name'],
                 'optional': []},
 'skill.rename': {'description': '修改原生角色自定义技能名，保留模板 ID、参数、轨道和页签成员。',
                  'required': ['id', 'name'],
                  'optional': []}}


def _sha(raw):
    return sha256(raw).hexdigest()


def _integer(fields, key):
    return s._field(fields, key, g.WIRE_VARINT).value


def _pair(root, skill_id):
    rows = s._field(root, 16).children()
    hits = [f for f in g._all(rows, 1) if any((n.wire_type == g.WIRE_VARINT and n.number in (1, 2) and (n.value == skill_id) for n in f.children()))]
    pair = s._one(hits, '原生技能配对项')
    s._require(all((_integer(pair.children(), i) == skill_id for i in (1, 2))), '技能配对 ID 不一致')
    return pair


def _tab(entries, skill_id):
    member = directory.Member(GROUP, skill_id)
    tab = s._one((t for t in entries if member in t.members), '原生技能目录')
    s._require(tab.entry_id is not None and tab.members.count(member) == 1, '技能目录重复或编号缺失')
    return tab


def _parts(root, entries, skill):
    s._require(skill.kind == KIND and skill.id_type == KIND and (skill.name is not None), '需要真实超限角色技能模板')
    s._require(_integer(skill.fields, 1) == skill.template_id, '技能模板编号不一致')
    parts = g._all(skill.fields, 4)
    kinds = [_integer(p.children(), 1) for p in parts]
    s._require(len(kinds) == len(set(kinds)) and {1, 21, 35, 36}.issubset(kinds), '技能组件缺少名称、参数或轨道，或组件类型重复')
    pair = _pair(root, skill.template_id)
    mirrors = g._all(pair.children(), 3)
    s._require([_integer(f.children(), 1) for f in mirrors] == kinds, '技能组件序列与配对项不同')
    for kind, item, copy in zip(kinds, parts, mirrors):
        if kind == 1:
            s._require(s._field(copy.children(), 11).data == b'', '技能配对名称结构未知')
        else:
            s._require(item.data == copy.data, f'技能组件 {kind} 与配对数据不一致')
    tab = _tab(entries, skill.template_id)
    return (dict(zip(kinds, parts)), pair, tab)


def _timelines(meta):
    repeated = (2, 3, 4, 5, 6, 7, 8, 11, 13, 15)
    result = []
    for number in (1, 4):
        for timeline in g._all(meta, number):
            fields = timeline.children()
            s._require(all((f.wire_type == 2 for f in fields if f.number in repeated)), '技能时间轴记录的字段类型未知')
            counts = {str(n): len(g._all(fields, n)) for n in repeated}
            result.append(dict(path=f'35/45/{number}', headerCount=counts['2'], otherRepeatedCount=sum(counts.values()) - counts['2'], messageCountByField=counts, sha256=_sha(timeline.data), otherFields=sorted({f.number for f in fields} - set(repeated))))
    return result


def _describe(root, entries, skill):
    parts, pair, tab = _parts(root, entries, skill)
    meta = s._field(parts[35].children(), 45).children()
    header = s._field(meta, 1).children()
    tracks = []
    for record in g._all(header, 2):
        group = record.children()
        labels = g._all(group, 1)
        label = labels[0].data.decode('utf8', 'replace') if len(labels) == 1 and labels[0].data is not None else None
        tracks.append(dict(name=label, fields=[x.number for x in group], bytes=len(record.data), sha256=_sha(record.data)))
    return dict(id=skill.template_id, name=skill.name, idType=skill.id_type, tabId=tab.entry_id, tabGroup=GROUP, matchingPair=True, componentKinds=list(parts), componentHashes={str(k): _sha(p.data) for k, p in parts.items()}, tracks=tracks, timelines=_timelines(meta), matchesBlankTimeline=_sha(parts[35].data) == EMPTY_TRACKS_SHA256, recordSha256=_sha(skill.entry_bytes), pairSha256=_sha(pair.data), runtimeVerified=False)


def inspect(data):
    root = g.parse_fields(s._payload(data))
    if g._all(root, 42) or not g._all(root, 15):
        return []
    result = []
    for skill in templates.read_templates(data):
        if skill.id_type != KIND:
            continue
        try:
            result.append(_describe(root, s._tabs(data), skill))
        except ValueError as exc:
            result.append(dict(id=skill.template_id, name=skill.name, idType=skill.id_type, unsupportedShape=True, diagnostic=str(exc), runtimeVerified=False))
    return result


def _append_pair(data, pair, ident):
    root = g.parse_fields(s._payload(data))
    sub = s._field(root, 16).children()
    for row in g._all(sub, 1):
        s._require(all((p.number not in (1, 2) or p.value != ident for p in row.children())), '目标技能已有配对记录')
    body = [replace(f, value=ident) if f.number in (1, 2) else f for f in pair.children()]
    copied = replace(pair, data=g.encode_fields(body))
    return s._wrap(s._edit(root, 16, g.encode_fields([*sub, copied])))


def _append_member(data, entries, tab, source_id, ident):
    new_member = directory.Member(GROUP, ident)
    s._require(all((new_member not in t.members for t in entries)), '目标技能 ID 已有目录记录')
    rows = s._field(g.parse_fields(s._payload(data)), 6).children()
    body = s._field(tab.raw, 3).children()
    sample = s._one((f for f in g._all(body, 5) if _integer(f.children(), 1) == GROUP and _integer(f.children(), 2) == source_id), '源技能页签成员')
    copied = replace(sample, data=g.encode_fields([replace(f, value=ident) if f.number == 2 else f for f in sample.children()]))
    rows[tab.index] = s._tab_body(tab, body + [copied])
    result, after = s._tab_write(data, entries, rows)
    s._require(s._get_tab(after, tab.entry_id).members == tab.members + [new_member], '技能页签成员读回不一致')
    return result


def apply(data, op):
    action = op.get('op')
    s._require(isinstance(action, str) and action in OPS, '未知原生技能操作')
    s._require(set(op) == {'op', *OPS[action]['required']}, '原生技能参数不匹配')
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42), '仅支持超限技能记录')
    ident = s._uint(op['id'], '技能 ID')
    s._require(templates.id_type(ident) == KIND and ident & 4194303, '需使用非零序号的角色技能 ID')
    name = op['name']
    s._require(isinstance(name, str) and name.strip() and name.isprintable(), '技能名为空或包含控制符')
    all_records = templates.read_templates(data)
    source_id = s._uint(op.get('sourceId', ident), '源技能 ID')
    source = s._one((t for t in all_records if t.template_id == source_id), '源技能')
    tabs = s._tabs(data)
    parts, pair, tab = _parts(root, tabs, source)
    name_block = parts[1].children()
    names = s._field(name_block, 11).children()
    edited = s._edit(names, 1, name.encode('utf8'))
    renamed = replace(parts[1], data=s._edit(name_block, 11, edited))
    expected = g.encode_fields([replace(f, value=ident) if f.number == 1 else renamed if f is parts[1] else f for f in source.fields])
    if action == 'skill.clone':
        s._require(all((t.template_id != ident for t in all_records)), '技能 ID 已存在')
        s._require(all((g.write_varint(source_id) not in part.data for k, part in parts.items() if k != 1)), '技能体内存在源 ID 引用，不能直接复制')
        result = records.append_record(data, ident, entry=expected).blob
        result = _append_pair(result, pair, ident)
        result = _append_member(result, tabs, tab, source_id, ident)
    else:
        result = records.replace_record_payload(data, ident, edited, block_index=source.component_kinds.index(1), payload_field=11).blob
    readback = templates.read_templates(result)
    actual = s._one((t for t in readback if t.template_id == ident), '写入的技能')
    s._require(actual.entry_bytes == expected and actual.name == name, '技能名称或配置读回失败')
    unchanged = lambda ts: [t.entry_bytes for t in ts if t.template_id != ident]
    s._require(unchanged(readback) == unchanged(all_records), '其他配置记录变化')
    verified = _describe(g.parse_fields(s._payload(result)), s._tabs(result), actual)
    s._require(verified['tabId'] == tab.entry_id, '技能分类发生变化')
    return (result, verified)
