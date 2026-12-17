from __future__ import annotations
import struct
import gil_container as gil
import graph_ops as graph
from graph_ops import _m, _v, _text
import library_ops as lib
import system_ops as sysops
import level_directory


def require(match, message):
    if not match:
        raise ValueError(message)


def get(field, number, kind=None):
    return graph._one([p for p in field.children() if p.number == number and (kind is None or lib._kind(p) == kind)], f'组件 {number}/{kind}')


def changed(field, target, replacement):
    require(field.children().count(target) == 1, '修改路径不唯一')
    return _m(field.number, *(replacement if f == target else f for f in field.children()))


def assign(row, path, replacement):
    key, *tail = path
    sub = get(row, *key) if type(key) == tuple else get(row, key)
    if tail:
        replacement = assign(sub, tail, replacement)
    return changed(row, sub, replacement)


def fetch(row, path):
    for key in path:
        row = get(row, *key) if type(key) == tuple else get(row, key)
    return row


def floating(no, x):
    return gil.Field(no, 5, value=struct.unpack('<I', struct.pack('<f', graph._number(x)))[0])


def bind(blob, args):
    skill, before, gid = (args['bindSkillId'], args['replaceGraphId'], args['graphId'])
    tabs = sysops._tabs(blob)
    for tab, group, uid in [(68, 7500, skill), (67, 7400, before), (67, 7400, gid)]:
        require(sysops._get_tab(tabs, tab).members.count(level_directory.Member(group, uid)) == 1, f'操控技能或操控图没有在页签内唯一登记 {uid}')
    for graph_id in (before, gid):
        require(graph._record(blob, graph_id).header[2] == 20010, '只能绑定操控技能图')
    root = gil.parse_fields(sysops._payload(blob))
    edited = {}
    links = []
    cooldowns = []
    for table, field in [(15, 4), (16, 3)]:
        row = graph._one([x for x in lib._rows(root, table) if lib._kind(x) == skill], f'技能表 {table}')
        require(get(row, 2).value == (36 if table == 15 else skill), '操控技能类型不符')
        path = [(field, 21), 30, 1]
        require(fetch(row, path + [1, 7]).value == 20006, '仅支持相同结构的瞬发操控技能')
        event = fetch(row, path + [5])
        links.append(event)
        require(get(event, 1).value == before, '当前技能图不是指定的旧图，已停止')
        previous = fetch(row, path + [3, 3]).value
        cooldowns.append(previous)
        value = args.get('cooldownMs', previous)
        replacement = assign(row, path + [5, 1], _v(1, gid))
        if previous != value:
            replacement = assign(replacement, path + [3, 3], _v(3, value))
        fields = sysops._field(root, table).children()
        root = lib._table(root, table, [replacement if f == row else f for f in fields])
        edited[table] = replacement
    require(links[0] == links[1] and cooldowns[0] == cooldowns[1], '操控技能配置与实例镜像分歧')
    result = sysops._wrap(gil.encode_fields(root))
    check = gil.parse_fields(sysops._payload(result))
    for table, field in [(15, 4), (16, 3)]:
        row = graph._one([x for x in lib._rows(check, table) if lib._kind(x) == skill], f'技能表 {table}')
        require(row == edited[table] and fetch(row, [(field, 21), 30, 1, 5, 1]).value == gid and (fetch(row, [(field, 21), 30, 1, 3, 3]).value == value), '操控图或冷却双表回读失败')
    return (result, dict(skillId=skill, oldGraphId=before, newGraphId=gid, oldCooldownMs=cooldowns[0], cooldownMs=value, verifiedTables=[15, 16]))
