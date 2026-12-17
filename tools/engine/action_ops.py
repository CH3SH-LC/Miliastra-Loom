from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import struct
import gil_container as g
import nodegraph_edit
import skill_ops as skill
import system_ops as s
import template_edit
from ui_ops import _int, _msg, _string, _replace_path
ACTION = 'skill.action'
CURRENT = 260128
LESSON = 250422
OPS = {'skill.action': {'description': '给超限角色空白普通技能配置动作、技能图事件和冷却。1001 配置右手表现，1025 为施法动作。hitMs 是动作时间轴上触发的毫秒数，0 '
                                 '表示第一帧。需先编写 20002 角色技能图，再单独设职业槽位。trigger 默认为 timeline。1025 可显式用 start '
                                 '配合 hitMs=0 在施放开始时触发，无需等待动画帧。timelineVersion 默认保留 260128，指定 250422 '
                                 '可使用完整时间轴结构。推荐为 7.2 新技能指定 '
                                 'editorValidated=true，按已试玩关卡重存后的格式完整填写动作片段和轨道。缺省关闭以复现旧构建，旧版空时间轴仅追加片段曾出现闪断。repeatsMs '
                                 '为附加触发时刻的毫秒列表，要求严格递增且在同一动作内。多次触发为超限 7.2 时间轴实验，须在游戏内确认连续命中。',
                  'required': ['id', 'animationId', 'graphId', 'hitMs', 'cooldownSeconds'],
                  'optional': ['timelineVersion', 'trigger', 'editorValidated', 'repeatsMs']}}


def _float(number, value):
    return g.Field(number, g.WIRE_32BIT, value=struct.unpack('<I', struct.pack('<f', value))[0])


def _read(fields, number, default=0.0):
    if not g._all(fields, number):
        return default
    raw = s._field(fields, number, g.WIRE_32BIT)
    return struct.unpack('<f', struct.pack('<I', raw.value))[0]


def _path(fields, *numbers):
    for n in numbers:
        fields = s._field(fields, n).children()
    return fields


def _graph_ids(root):
    if not g._all(root, 10):
        return set()
    records = nodegraph_edit.parse_graph_table(root).records
    return {r.graph_id for r in records if r.header.get(1) == 10000 and r.header.get(2) == 20002 and (r.header.get(3) == 21001) and (r.node_count > 0)}


def _initial_parts(root, tabs, entry):
    skill._tab(tabs, entry.template_id)
    pair = skill._pair(root, entry.template_id)
    body = g._all(entry.fields, 4)
    s._require([f.data for f in body] == [f.data for f in g._all(pair.children(), 3)], '旧版技能配对记录不匹配')
    s._require([skill._integer(f.children(), 1) for f in body] == [1, 21, 35, 36], '旧版技能组件不匹配')
    meta = _path(body[2].children(), 45)
    s._require(not g._all(meta, 3) and skill._integer(meta, 2) == 1, '不是初版技能格式')
    return {skill._integer(f.children(), 1): f for f in body}


def _describe(template, parts, graphs):
    timeline = _path(parts[35].children(), 45)
    axis = _path(timeline, 1)
    if not g._all(axis, 3):
        return None
    clip = _path(axis, 3)
    events = [r for r in axis if r.number in (4, 6)]
    s._require(events and (len(events) == 1 or all((r.number == 6 for r in events))), '技能图事件不一致')
    event = events[0]
    fields = event.children()
    graph_id = skill._integer(fields, 1)
    initial = not g._all(timeline, 3) and skill._integer(timeline, 2) == 1
    labels = {skill._integer(t.children(), 2): s._field(t.children(), 1).data for t in g._all(axis, 2)}
    tracks = {} if initial else {skill._integer(t.children(), 2): skill._integer(t.children(), 6) for t in g._all(axis, 2)}
    clip_id = None if initial else skill._integer(clip, 6)
    links = []
    if event.number == 6:
        if initial:
            s._require(s._field(fields, 3).data == labels.get(1), '旧版事件轨道名不符')
        else:
            links.append((skill._integer(fields, 5), skill._integer(fields, 6), skill._integer(fields, 7), 1))
    multi = {}
    if len(events) > 1:
        s._require(not initial and g._all(timeline, 3) and (skill._integer(timeline, 3) == CURRENT), '仅支持 7.2 轨道上的重复触发')
        times = [_read(fields, 4)]
        for event2 in events[1:]:
            row = event2.children()
            s._require(skill._integer(row, 1) == graph_id and s._field(row, 3).data == labels.get(1), '额外事件需使用同一张图及同一轨道')
            links.append((skill._integer(row, 5), skill._integer(row, 6), skill._integer(row, 7), 1))
            times.append(_read(row, 4))
        _pulse_times(times, skill._integer(clip, 2))
        multi = {'pulseTimesMs': times}
    items = []
    for state in g._all(axis, 7):
        row = state.children()
        if initial:
            s._require(s._field(row, 2).data == labels.get(2), '旧版状态轨道名不符')
        else:
            links.append((skill._integer(row, 6), skill._integer(row, 7), skill._integer(row, 8), 2))
        effect = _path(row, 21)
        if skill._integer(effect, 1) == 1:
            prop = _path(effect, 11)
            items.append(dict(assetId=skill._integer(prop, 1), socket=s._field(prop, 2).data.decode('utf8'), durationMs=_read(row, 4)))
    config = _path(parts[21].children(), 30, 1, 3)
    return dict(id=template.template_id, name=template.name, **multi, timelineVersion=skill._integer(timeline, 3) if g._all(timeline, 3) else None, clipFields=[x.number for x in clip], clipEnd=_read(clip, 8) if g._all(clip, 8) else None, axisFlag=skill._integer(axis, 16) if g._all(axis, 16) else None, animationId=skill._integer(clip, 2), speed=_read(clip, 3), graphId=graph_id, graphFound=graph_id in graphs, trigger='start' if event.number == 4 else 'timeline', hitMs=0.0 if event.number == 4 else _read(fields, 4), cooldownSeconds=_read(config, 1), props=items, trackIds=list(tracks.values()), clipId=clip_id, eventIds=[x[0] for x in links], linked=graph_id in graphs and len({x[0] for x in links}) == len(links) and all((c == clip_id and t == tracks.get(k) for _, c, t, k in links)), runtimeVerified=False)


def inspect(data):
    root = g.parse_fields(s._payload(data))
    if g._all(root, 42) or not g._all(root, 15):
        return []
    entries = [t for t in template_edit.read_templates(data) if t.id_type == skill.KIND]
    if not entries:
        return []
    results = []
    graphs = _graph_ids(root)
    for entry in entries:
        try:
            tabs = s._tabs(data)
            try:
                parts, _, _ = skill._parts(root, tabs, entry)
            except ValueError:
                if g._all(root, 29):
                    raise
                parts = _initial_parts(root, tabs, entry)
            summary = _describe(entry, parts, graphs)
            if summary:
                results.append(summary)
        except ValueError as error:
            results.append(dict(id=entry.template_id, name=entry.name, diagnostic=str(error), unsupportedShape=True, runtimeVerified=False))
    return results


def _numbers(part, seconds):
    fields = part.children()
    values = _path(fields, 30, 1, 3)
    s._require(skill._integer(values, 2) == 1 and (not g._all(values, 1)), '需启用冷却且当前冷却为零')
    if seconds == 0:
        return part
    value = _msg(3, _float(1, seconds), *values)
    return _msg(4, *_replace_path(fields, [30, 1, 3], value))


def _lesson_timeline(fields, axis):
    headers = [_msg(2, *(x for x in track.children() if x.number in (1, 2, 3, 4, 6))) for track in g._all(axis, 2)]
    body = _msg(1, *headers, *(x for x in axis if x.number not in (2, 16)))
    meta = _path(fields, 45)
    s._require(skill._integer(meta, 2) == 21 and skill._integer(meta, 3) == CURRENT, '需要已确认的角色普通技能时间轴')
    return _msg(4, _int(1, 35), _msg(45, body, _int(2, 21), _int(3, LESSON)))


def _pulse_times(times, animation):
    s._require(1 < len(times) <= 7 and animation in (1001, 1025) and (times[0] >= 0) and all((a < b for a, b in zip(times, times[1:]))) and (times[-1] < (1833.333 if animation == 1001 else 1000.0)), '重复触发须在同一动作内严格递增，当前写入器支持最多 7 次触发')


def _motion(part, animation, graph_id, hit, version, trigger, editor_validated=False, repeats=()):
    fields = part.children()
    axis = _path(fields, 45, 1)
    tracks = {skill._integer(f.children(), 2): f.children() for f in g._all(axis, 2)}
    graph_track, prop_track = (tracks[1], tracks[2])
    clip_id = 268435457
    if editor_validated:
        s._require(skill._integer(axis, 16) == 5, '未识别的空技能时间轴')
        axis = [_int(16, 1) if f.number == 16 else f for f in axis]
    extra = [_msg(3, _int(2, animation), _float(3, 1.0), _int(6, clip_id), *([_float(8, 1.0)] if editor_validated else []))]
    if trigger == 'start':
        extra.append(_msg(4, _int(1, graph_id)))
    else:
        for index, at in enumerate((hit, *repeats)):
            extra.append(_msg(6, _int(1, graph_id), replace(s._field(graph_track, 1), number=3), *([_float(4, at)] if at else []), _int(5, 1073741825 + index), _int(6, clip_id), _int(7, skill._integer(graph_track, 6))))
    if animation == 1001:
        prop = _msg(11, _int(1, 10002152), _string(2, 'GI_WeaponR'), _msg(3), _msg(4), _float(5, 1.0), _int(6, 1), _int(7, 1), *([_msg(8)] if editor_validated else []))
        extra.append(_msg(7, replace(s._field(prop_track, 1), number=2), _float(4, 1833.33301), _int(5, 1), _int(6, 1073741832), _int(7, clip_id), _int(8, skill._integer(prop_track, 6)), _msg(21, _int(1, 1), prop)))
    rows = sorted(axis + extra, key=lambda x: x.number)
    if version == LESSON:
        return _lesson_timeline(fields, rows)
    timeline = _msg(1, *rows)
    return _msg(4, *_replace_path(fields, [45, 1], timeline))


def _write(root, ident, changes):
    for section, field in ((15, 4), (16, 3)):
        rows = s._field(root, section).children()
        target = s._one((r for r in g._all(rows, 1) if skill._integer(r.children(), 1) == ident), '技能记录')

        def edit(f):
            if f.number == field:
                kind = skill._integer(f.children(), 1)
                if kind in changes:
                    return replace(changes[kind], number=field)
            return f
        updated = _msg(1, *(edit(f) for f in target.children()))
        table = _msg(section, *(updated if r is target else r for r in rows))
        root = [table if x.number == section else x for x in root]
    return s._wrap(g.encode_fields(root))


def apply(data, op):
    keys = {'op', *OPS[ACTION]['required']}
    s._require(op.get('op') == ACTION and keys <= set(op) <= keys.union(OPS[ACTION]['optional']), '原生技能动作需要完整参数')
    version = s._uint(op.get('timelineVersion', CURRENT), '时间轴版本')
    s._require(version in (CURRENT, LESSON), '未核对的技能时间轴版本')
    validated = op.get('editorValidated', False)
    s._require(type(validated) is bool and (not validated or version == CURRENT), 'editorValidated 只适用于 260128 时间轴且必须为布尔值')
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42), '仅支持超限模式')
    if validated:
        s._require(s._field(root, 43).data.startswith(b'7.2.'), '仅核实 7.2 超限动作')
    ident = s._uint(op['id'], '技能 ID')
    animation = s._uint(op['animationId'], '动作 ID')
    graph_id = s._uint(op['graphId'], '客户端技能图 ID')
    s._require(animation in (1001, 1025), '仅支持已有动作样本 1001、1025')
    hit = s._float(op['hitMs'], '触发时刻')
    trigger = op.get('trigger', 'timeline')
    s._require(trigger == 'timeline' or (trigger == 'start' and animation == 1025 and (hit == 0)), '仅 1025 动作支持 trigger=start，且 hitMs 必须为 0')
    s._require(0 <= hit < (1833.333 if animation == 1001 else 1000.0), '触发时刻需在动作内，1025 只允许在首秒内编排')
    repeats = []
    if 'repeatsMs' in op:
        s._require(isinstance(op['repeatsMs'], list) and version == CURRENT and validated and (trigger == 'timeline'), '重复触发仅支持 7.2 完整时间轴事件')
        repeats = [s._float(t, '额外触发时刻') for t in op['repeatsMs']]
        _pulse_times([hit, *repeats], animation)
    cooldown = s._float(op['cooldownSeconds'], '冷却秒数')
    s._require(cooldown >= 0, '冷却时间不能为负')
    s._require(graph_id in _graph_ids(root), '缺少 20002 角色技能图，不能用服务端图或实体代替')
    template = s._one((t for t in template_edit.read_templates(data) if t.template_id == ident), '技能模板')
    parts, _, _ = skill._parts(root, s._tabs(data), template)
    s._require(skill._sha(parts[35].data) == skill.EMPTY_TRACKS_SHA256, '仅支持已核验的空白时间轴，不会覆盖已有动作')
    s._require(skill._integer(_path(parts[21].children(), 30, 1, 1), 4) == 2, '当前技能类别不匹配')
    changes = {21: _numbers(parts[21], cooldown), 35: _motion(parts[35], animation, graph_id, hit, version, trigger, validated, repeats)}
    result = _write(root, ident, changes)
    detail = s._one((x for x in inspect(result) if x['id'] == ident), '写回技能动作')
    if validated:
        s._require(detail.get('clipEnd') == 1.0 and detail.get('axisFlag') == 1, '编辑器动作片段回读不符')
    s._require(not detail.get('unsupportedShape') and detail['animationId'] == animation and (detail['timelineVersion'] == version) and detail['graphFound'] and (detail['graphId'] == graph_id) and (detail['trigger'] == trigger) and (detail['hitMs'] == hit) and (detail['cooldownSeconds'] == cooldown) and (detail.get('pulseTimesMs', [detail['hitMs']]) == [hit, *repeats]) and (detail['speed'] == 1) and detail['linked'] and (len(detail['props']) == int(animation == 1001)), '技能动作、冷却、事件或状态读回不一致')
    return (result, detail)
