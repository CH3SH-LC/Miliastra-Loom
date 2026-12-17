from __future__ import annotations
from contracts import load, pairs
import hashlib
from dataclasses import replace
from pathlib import Path
from collections import Counter
import math
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
import engine as eng
import gil_container as g
import graph_ops as graph
import system_ops as system
import hit_ops
import level_directory as directory
import world_ops
from graph_ops import _m, _v, _raw


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def apply_steps(data, steps):
    writers = eng.operations()[1]
    for step in steps:
        data, report = writers[step['op']](data, step)
        need(report.get('ok') is not False, '写入未完成')
    return data


def step_node(number, *values):
    return dict(node=number, args={str(i): x for i, x in enumerate(values)})


def expr_event(port=0):
    return {'from': 'event', 'port': port}


def when(a, title, actions, event=71, offset=0):
    return dict(op='logic.when', name=title, entityId=a['host'], graphId=a['graphId'] + offset, event=event, actions=actions, registerInGraphTab=0, allowSharedGraphTab=True)


def object_id(data, source, target):
    need(source != target and source >> 16 == target >> 16 and (source >> 22 == 257) and target & 65535, '仅支持同类型、同协作区段的物件')
    old, new = (g.write_varint(source), g.write_varint(target))
    env = g.decode_container(data)
    parts = g.parse_fields(env.payload)
    need(env.payload.count(old) == 2 and new not in env.payload, '源物件存在额外引用或新编号被占用')
    ent = [e for e in eng._read(data)[1] if e.entity_id == source]
    need(len(ent) == 1 and world_ops.inspect_object(ent[0])['objectEditable'], '找不到可编辑的物件')
    table = system._field(parts, 5)
    records = table.children()
    obj = system._one((r for r in records if r.number == 1 and system._field(r.children(), 1, 0).value == source), '物件')
    body = obj.children()
    system._field(body, 1, 0).value = target
    obj.data = g.encode_fields(body)
    table.data = g.encode_fields(records)
    directory_field = system._field(parts, 6)
    tabs = directory_field.children()
    tab = system._one((t for t in system._tabs(data) if any((m.member_id == source for m in t.members))), '物件页签')
    page = system._field(tab.raw, 3).children()
    ref = system._one((r for r in page if r.number == 5 and system._field(r.children(), 2, 0).value == source), '页签引用')
    pair = ref.children()
    system._field(pair, 2, 0).value = target
    ref.data = g.encode_fields(pair)
    tabs[tab.index] = system._tab_body(tab, page)
    directory_field.data = g.encode_fields(tabs)
    payload = g.encode_fields(parts)
    need(payload.count(new) == 2 and payload.replace(new, old) == env.payload, 'ID 变换影响了无关数据')
    result = g.encode_container(replace(env, payload=payload))
    need(sum((e.entity_id == target for e in eng._read(result)[1])) == 1, '物件改号未保留')
    return result


def deploy(data, title, ids, gid):
    need(1073741824 < gid < 1077936128 and len(ids) == len(set(ids)) > 0, '组号不在允许范围或成员重复')
    env = g.decode_container(data)
    parts = g.parse_fields(env.payload)
    need(g.write_varint(gid) not in env.payload, '编号已出现，请另选不与已有资源冲突的组号')
    refs = (env.payload, system._field(parts, 5).children(), system._tabs(data))
    for i in ids:
        need(not deployment_issue(data, i, refs), f'物件 {i} 存在其他引用、未登记或初始创建状态不明')
    group = system._field(parts, 33)
    need(not group.data, '当前只支持空的布设组表，已有组请保留')
    directory_field = system._field(parts, 6)
    tabs = directory_field.children()
    page = system._one((t for t in tabs if t.number == 1 and any((x.number == 1 and x.value == 35 for x in t.children()))), '布设组页签')
    meta = page.children()
    body = system._field(meta, 3)
    need(not any((f.number == 5 for f in body.children())), '布设组页签中已有成员')
    group.data = g.encode_fields([_m(1, _v(1, gid), _raw(2, title.encode()), _raw(4, b''.join((g.write_varint(i) for i in ids))))])
    body.data += g.encode_fields([_m(5, _v(1, 4800), _v(2, gid))])
    page.data = g.encode_fields(meta)
    directory_field.data = g.encode_fields(tabs)
    model = {e.entity_id: e for e in eng._read(data)[1]}
    entity_table = system._field(parts, 5)
    members = entity_table.children()
    changed = set()
    for r in members:
        if r.number != 1:
            continue
        sub = r.children()
        uid = system._field(sub, 1, 0).value
        if uid not in ids:
            continue
        member = model[uid]
        need(member.entity_id >> 22 == 257 and (not world_ops._static_flag(member)), '布设组仅收录未挂图的标准动态物件')
        born = system._one((f for f in sub if f.number == 6 and f.data == g.encode_fields([_v(1, 4), _m(14, _v(1, 1))])), '初始创建字段')
        born.data = g.encode_fields([_v(1, 4), _m(14)])
        r.data = g.encode_fields(sub)
        changed.add(uid)
    need(changed == set(ids), '组内存在未找到的物件')
    entity_table.data = g.encode_fields(members)
    out = g.encode_container(replace(env, payload=g.encode_fields(parts)))
    actual = g.parse_fields(g.decode_container(out).payload)
    row = system._field(system._field(actual, 33).children(), 1).children()
    need(system._field(row, 1, 0).value == gid and system._field(row, 2).data.decode() == title and (system._field(row, 4).data == b''.join((g.write_varint(i) for i in ids))), '组定义回读失败')
    need(sum((m.group == 4800 and m.member_id == gid for t in system._tabs(out) for m in t.members)) == 1, '组目录回读失败')
    for e in eng._read(out)[1]:
        if e.entity_id in ids:
            need(e.component(6, 4).payload.data == b'', '初始创建仍开启')
    return out


def key_action(data, graph_id, name, number):
    need(1082130432 < graph_id < 1086324736, '客户端图编号错误')
    tabs = system._tabs(data)
    tab = system._get_tab(tabs, hit_ops.TAB)
    need(all((m.group == hit_ops.GROUP for m in tab.members)), '角色技能图页签不符')
    need(graph_id not in eng._read(data)[2].graph_ids and all((m.member_id != graph_id for t in tabs for m in t.members)), '技能图编号重复')
    plan = hit_ops._notify_plan(graph_id, name)
    plan['nodes'][1]['definitionId'] = 200262
    comp = graph._compiler()
    rec = comp._encode_graph_record(plan, comp._node_ledger())
    content = system._field(rec.children(), 1).children()
    target = g._all(content, 3)[1]
    fields = target.children()
    pin = hit_ops._pin(200262, 3, 0, {0: number})
    target.data = g.encode_fields([f for f in fields if f.number <= 4] + [pin] + [f for f in fields if f.number > 4])
    out = comp._insert_graph_record(data, _m(1, _m(1, *content)))
    rows = system._field(g.parse_fields(system._payload(out)), 6).children()
    rows[tab.index] = system._tab_body(tab, [*system._field(tab.raw, 3).children(), _m(5, _v(1, hit_ops.GROUP), _v(2, graph_id))])
    out, after = system._tab_write(out, tabs, rows)
    graph._check_created(out, plan, {})
    node = graph._record(out, graph_id).nodes[1]
    need(system._get_tab(after, hit_ops.TAB).members.count(directory.Member(hit_ops.GROUP, graph_id)) == 1 and g._all(node.fields, 4) == [pin], '关键行为图引脚或页签不一致')
    return out


def deployment_issue(data, ident, parsed=None):
    if parsed is None:
        payload = g.decode_container(data).payload
        parsed = (payload, system._field(g.parse_fields(payload), 5).children(), system._tabs(data))
    payload, records, tabs = parsed
    key = g.write_varint(ident)
    if payload.count(key) != 2:
        return '编号在副本中出现的次数不等于实体和页签各一次'
    if sum((1 for t in tabs for m in t.members if m.member_id == ident)) != 1:
        return '实体页签引用不唯一'
    if not any((r.number == 1 and key in r.data and (system._field(r.children(), 1, 0).value == ident) and (sum((f.number == 6 and f.data == g.encode_fields([_v(1, 4), _m(14, _v(1, 1))]) for f in r.children())) == 1) for r in records)):
        return '初始创建没有开启或结构未知'
    return None


def load_report(data, a):
    cell = a['cellSize']
    center = a['viewer']

    def grid(point):
        return tuple((math.floor(point[i] / cell) for i in (0, 2)))
    local = grid(center)
    buckets = Counter()
    result = []
    skipped = []
    payload = g.decode_container(data).payload
    parsed = (payload, system._field(g.parse_fields(payload), 5).children(), system._tabs(data))
    for e in eng._read(data)[1]:
        if e.entity_id >> 22 != 257:
            continue
        pos = eng._entity_info(e)['position']
        key = grid(pos)
        buckets[key] += 1
        if max((abs(key[i] - local[i]) for i in (0, 1))) <= a['radiusCells']:
            continue
        try:
            if not world_ops._static_flag(e):
                issue = deployment_issue(data, e.entity_id, parsed)
                if issue:
                    skipped.append({'entityId': e.entity_id, 'reason': issue})
                else:
                    result.append(e.entity_id)
        except ValueError as exc:
            skipped.append({'entityId': e.entity_id, 'reason': str(exc)})
    return dict(originCell=local, objects=sum(buckets.values()), cells=[dict(cell=k, count=v) for k, v in buckets.most_common()], candidates=sorted(result), skipped=skipped, requireReview='只排除可识别的额外编号引用。请核对碰撞、任务、动态寻址和进场路线后选择延迟创建的成员。')
