from __future__ import annotations
from contracts import load, pairs
import struct
import gil_container as g
import graph_ops as graph
from graph_ops import _m, _v
import library_ops as lib
import system_ops as s
CREATE = 'status.createBlank'
TIMED = 'status.createTimed'
OPS = {'status.createBlank': {'description': '按超限已知格式创建独立的默认单位状态，同步两张配置表和状态页签。尚未配置状态效果或施加者。',
                        'required': ['id', 'name'],
                        'optional': []},
 'status.createTimed': {'description': '在超限单位状态双表同时设置两个候选时间字段。字段语义为推断，以游戏内状态变更回调为准。',
                        'required': ['id', 'name', 'seconds'],
                        'optional': []},
 'status.rename': {'description': '给默认单位状态改名，保留同编号运行记录。拒绝修改不符合默认结构的状态。',
                   'required': ['id', 'name'],
                   'optional': []}}


def _base(k, seconds=1):
    bits = struct.unpack('<I', struct.pack('<f', seconds))[0]
    f = lambda n: g.Field(n, g.WIRE_32BIT, value=bits)
    tags = b''.join((g.write_varint(v) for v in range(1402, 1406)))
    native = _m(1, _m(1, f(1), _m(2, _v(501, 20003)), _v(5, 1), _v(6, 1), f(9)), _m(2, _v(1, 1), _v(3, 1), _v(4, 1)), _m(3, g.Field(2, 2, data=tags)), _m(4), _m(5), _v(6, 30001))
    return _m(k, _v(1, 6), _m(21, native))


def _rows(key, name, seconds=1):
    title = g.Field(1, 2, data=name.encode('utf8'))
    return (_m(1, _v(1, key), _v(2, 1), _m(4, _v(1, 1), _m(11, title)), _base(4, seconds)), _m(1, _v(1, key), _v(2, key), _m(3, _v(1, 1), _m(11)), _base(3, seconds)))


def _read(root, tabs, key, name):
    template = s._one((x for x in lib._rows(root, 15) if lib._kind(x) == key), '单位状态定义')
    part = s._one((x for x in g._all(template.children(), 4) if lib._kind(x) == 6), '单位状态配置')
    config = part
    for field in (21, 1, 1):
        config = s._field(config.children(), field)
    bits = s._field(config.children(), 1, g.WIRE_32BIT).value
    value = struct.unpack('<f', struct.pack('<I', bits))[0]
    s._require(value.is_integer() and 1 <= value <= 60, '状态时间超出已支持格式')
    seconds = int(value)
    for k, expected in zip((15, 16), _rows(key, name, seconds)):
        pair = s._one((x for x in lib._rows(root, k) if lib._kind(x) == key), f'状态记录 {k}')
        s._require(pair == expected, f'状态表 {k} 的内容不符合默认结构')
    found = [t.entry_id for t in tabs for m in t.members if m == s.directory.Member(1900, key)]
    s._require(found == [11], '状态未唯一登记到状态页签')
    info = dict(id=key, name=name, tabId=11, paired=True, defaultOnly=seconds == 1, runtimeVerified=False)
    if seconds != 1:
        info.update(timeFields=[value, value], timeSemantics='unverified')
    return info


def inspect(data):
    if graph._mode(data) != 'beyond':
        return []
    root = g.parse_fields(s._payload(data))
    result = []
    for x in s.templates.read_templates(data):
        if x.kind != 1 or x.id_type != 1:
            continue
        try:
            result.append(_read(root, s._tabs(data), x.template_id, x.name or ''))
        except (ValueError, KeyError, IndexError):
            result.append(dict(id=x.template_id, unsupportedShape=True, runtimeVerified=False))
    return result


def apply(data, step):
    op = step['op']
    graph._keys(step, ('op', 'id', 'name', 'seconds') if op == TIMED else ('op', 'id', 'name'))
    s._require(op in OPS, '未知状态操作')
    key = lib._object_id(step['id'])
    name = lib._name(step['name'])
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42) and s._field(root, 43).data.startswith(b'7.2.'), '仅支持 7.2 超限状态')
    tabs = s._tabs(data)
    all_templates = s.templates.read_templates(data)
    s._require(all((x.kind != 1 or x.name != name for x in all_templates)), '单位状态已使用该名称')
    seconds = step.get('seconds', 1)
    if op == TIMED:
        s._require(type(seconds) is int and 2 <= seconds <= 60, '实验时间仅支持 2 至 60 的整数')
    definition, pair = _rows(key, name, seconds)
    if op in (CREATE, TIMED):
        for k in (15, 16):
            s._require(not any((lib._kind(x) == key for x in lib._rows(root, k))), '状态记录已存在')
        root = lib._add(lib._add(root, 15, definition), 16, pair)
        root = lib._register(root, tabs, 11, (1900, key))
    else:
        templ = s._one((x for x in all_templates if x.template_id == key and x.kind == 1), '已有状态')
        s._require(_read(root, tabs, key, templ.name or '')['defaultOnly'], '仅允许对默认状态改名')
        entries = s._field(root, 15).children()
        original = _rows(key, templ.name)[0]
        entries[entries.index(original)] = definition
        root = lib._table(root, 15, entries)
    out = s._wrap(g.encode_fields(root))
    check = s._one((x for x in inspect(out) if x['id'] == key), '状态回读')
    s._require(check.get('name') == name and check['paired'], '状态配对回读不符')
    return (out, check)
