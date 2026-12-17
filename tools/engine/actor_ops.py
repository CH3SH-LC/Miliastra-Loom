from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import gil_container as g
import graph_ops as graph
import logic_ops as logic
import level_directory as directory
import system_ops as s
from summon_ops import CHARACTER, _host
from ui_ops import _sub
from graph_ops import _m
ACTION = 'character.when'
OPS = {'character.when': {'description': '为超限默认角色创建事件图，并同步角色模板及实例。语法同 logic.when，要求登记根页签 4。支持创建 71、计时器 '
                                   '83、单位状态结束 299、变更 300、受击 304、命中 305、客户端通知 392、被恢复生命值 584、背包道具新增 '
                                   '681。694–696 不建议用于新角色，装备事件应挂在道具上。392 事件表示收到通知，305 表示命中，需要分别记录。',
                    'required': ['name', 'entityId', 'graphId', 'event', 'actions'],
                    'optional': ['registerInGraphTab',
                                 'allowSharedGraphTab',
                                 'shareEntityQueries',
                                 'shareActionInputs',
                                 'shareBranchInputs']}}


def inspect(data):
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42) and s._field(root, 43).data.startswith(b'7.2.'), '仅支持 7.2 超限默认角色')
    source = _host(root, 4)[-1]
    s._require(source == replace(_host(root, 5)[-1], number=7), '角色模板与实例挂载不同')
    ids = graph.gm._mounted(source.children())
    s._require(len(ids) == len(set(ids)) <= 10, '角色挂载重复或超过十图')
    members = s._get_tab(s._tabs(data), 4).members
    for ident in ids:
        s._require(members.count(directory.Member(800, ident)) == 1 and graph._record(data, ident).header[2] == 20000, '角色图页签或图类型异常')
    return ids


def apply(data, op):
    s._require(op.get('op') == ACTION and op.get('entityId') == CHARACTER, '只支持默认角色的原生事件')
    s._require(type(op.get('event')) is int and op['event'] in (71, 83, 299, 300, 304, 305, 392, 584, 681, 694, 695, 696), '仅支持创建、计时器、单位状态结束或变更、受击、命中、技能通知、被恢复生命值、道具新增、装备初始化和穿脱事件')
    s._require(op.get('registerInGraphTab', 0) == 0, '角色事件只登记超限默认图页签')
    previous = inspect(data)
    s._require(len(previous) < 10, '角色挂载将超过十图')
    handler = dict(op, op='logic.when', registerInGraphTab=0)
    handler.setdefault('allowSharedGraphTab', True)
    mounted, detail = logic.apply(data, handler)
    root = g.parse_fields(s._payload(mounted))
    sec, rows, row, parts, old = _host(root, 4)
    copied = replace(_host(root, 5)[-1], number=old.number)
    updated = _m(1, *_sub(parts, old, copied))
    result = s._wrap(g.encode_fields(_sub(root, sec, _m(4, *_sub(rows, row, updated)))))
    after = inspect(result)
    s._require(after == previous + [op['graphId']], '新增角色图挂载不一致')
    return (result, dict(detail, characterMounts=after, characterId=CHARACTER, runtimeVerified=False))
