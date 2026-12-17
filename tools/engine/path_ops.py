from __future__ import annotations
from contracts import load, pairs
import struct
import gil_container as g
import graph_ops as graph
from graph_ops import _m, _v
import library_ops as lib
import system_ops as s
CREATE, UPDATE = ('path.create', 'path.update')
OPS = {'path.create': {'description': '在超限路径管理的默认页签新建双路点路径。每点填写世界 position 和 rotation 三元组。依据 6.2.54 已知格式，在 7.2 '
                                '副本离线验证，未实机确认。',
                 'required': ['id', 'name', 'points'],
                 'optional': []},
 'path.update': {'description': '修改已识别双路点路径名称或两端位姿。保留路径编号、路点编号和全部引用。仅处理与已知格式相符的路径。',
                 'required': ['id'],
                 'optional': ['name', 'points']}}


def _key(k):
    s._require(type(k) is int and 1073741824 < k < 1077936128, '路径编号不在路径索引范围内')
    return k


def _points(items):
    s._require(isinstance(items, list) and len(items) == 2, '仅验证了两个路点的结构')
    result = []
    for p in items:
        s._require(isinstance(p, dict) and set(p) == {'position', 'rotation'}, '路点需要 position 和 rotation')
        result.append({k: s._vector(p[k], k) for k in ('position', 'rotation')})
    s._require(result[0]['position'] != result[1]['position'], '两路点不能重合')
    return result


def _vec(tag, xyz):
    return _m(tag, *(g.Field(i, g.WIRE_32BIT, value=struct.unpack('<I', struct.pack('<f', v))[0]) for i, v in enumerate(xyz, 1) if v != 0))


def _row(k, name, points):

    def point(i, p):
        tail = (_v(501, 1),) if i == 3 else ()
        return _m(3, _v(1, i), _vec(2, p['position']), _vec(3, p['rotation']), *tail)
    route = _m(1, _v(1, k), point(2, points[0]), point(3, points[1]), _v(501, 1))
    identity = _m(11, _m(1), _m(2), _vec(3, [1, 1, 1]), _v(501, 4294967295))
    return _m(1, _v(1, k), _m(4, _v(1, 1), _m(11, g.Field(1, 2, data=name.encode('utf8')))), _m(4, _v(1, 54), _m(64, route)), _m(5, _v(1, 1), identity))


def _at(parts, *keys):
    for key in keys:
        parts = s._field(parts, key).children()
    return parts


def _patrol_refs(root, k):
    result = []
    for table in (4, 8, 5):
        if not g._all(root, table):
            continue
        for row in lib._rows(root, table):
            for f in g._all(row.children(), 6 if table == 4 else 5):
                if lib._kind(f) != 65 or g.write_varint(k) not in f.data:
                    continue
                for template in g._all(_at(f.children(), 70, 1), 2):
                    for route in g._all(template.children(), 4):
                        if lib._id(route.children()) == k:
                            result.append(dict(table=table, id=lib._kind(row), pointIds=[lib._kind(x) for x in g._all(route.children(), 2)]))
    return result


def _read(row, root, tabs):
    k = _key(lib._kind(row))
    content = {lib._kind(x): x.children() for x in g._all(row.children(), 4)}
    name = graph._string(_at(content[1], 11), 1)
    route = _at(content[54], 64, 1)
    points = _points([dict(position=s._read_vec(s._field(p.children(), 2).data), rotation=s._read_vec(s._field(p.children(), 3).data)) for p in g._all(route, 3)])
    s._require(_row(k, name, points) == row, '不是已核对的默认双路点结构')
    members = [tab.entry_id for tab in tabs for m in tab.members if m == s.directory.Member(4900, k)]
    s._require(len(members) == 1 and members[0] is not None, '路径页签缺失或重复')
    refs = _patrol_refs(root, k)
    s._require(all((ref['pointIds'] == [2, 3] for ref in refs)), '巡逻使用的路点和路径不一致')
    return dict(id=k, name=name, points=points, pointIds=[2, 3], tabId=members[0], observedPatrolRefs=refs, runtimeVerified=False)


def inspect(data):
    if graph._mode(data) != 'beyond':
        return []
    root = g.parse_fields(s._payload(data))
    result = []
    if not g._all(root, 32) or not s._field(root, 32).data:
        return result
    tabs = s._tabs(data)
    for row in lib._rows(root, 32):
        try:
            result.append(_read(row, root, tabs))
        except (ValueError, IndexError, KeyError, TypeError, UnicodeError):
            result.append(dict(unsupportedShape=True, runtimeVerified=False))
    return result


def apply(data, step):
    op = step.get('op')
    s._require(op in OPS, '未知路径操作')
    graph._keys(step, ('op', *OPS[op]['required']), OPS[op]['optional'])
    k = _key(step['id'])
    root = g.parse_fields(s._payload(data))
    s._require(graph._mode(data) == 'beyond' and s._field(root, 43).data.startswith(b'7.2.'), '只在 7.2 超限副本写入路径')
    rows = s._field(root, 32).children()
    tabs = s._tabs(data)
    old = inspect(data)
    s._require(not any((x.get('unsupportedShape') for x in old)) and len(old) == len(rows), '已有路径包含不支持的结构')
    s._require(len({x['id'] for x in old}) == len(old), '已有路径 ID 重复')
    if op == CREATE:
        s._require(not any((x['id'] == k for x in old)) and (not _patrol_refs(root, k)), '路径 ID 已占用或被引用')
        root = lib._register(root, tabs, 36, (4900, k))
        prior = {}
    else:
        prior = s._one((x for x in old if x['id'] == k), '已有路径')
    name = lib._name(step.get('name', prior.get('name')))
    points = _points(step.get('points', prior.get('points')))
    s._require(not any((x['name'] == name and x['id'] != k for x in old)), '路径名称已使用')
    row = _row(k, name, points)
    if op == CREATE:
        rows.append(row)
    else:
        idx = next((i for i, r in enumerate(rows) if lib._kind(r) == k))
        s._require(row != rows[idx], '路径没有变化')
        rows[idx] = row
    out = s._wrap(g.encode_fields(lib._table(root, 32, rows)))
    result = s._one((x for x in inspect(out) if x.get('id') == k), '路径回读')
    s._require(result['points'] == points and result['name'] == name and (result['observedPatrolRefs'] == prior.get('observedPatrolRefs', [])), '路点或巡逻引用发生意外变化')
    return (out, result)
