from __future__ import annotations
import struct
from dataclasses import replace
from world_codec import g, graph, system, _m, _raw, _v, ROOT, sha, need


def f32(n, x):
    return g.Field(n, 5, value=struct.unpack('<I', struct.pack('<f', x))[0])


def fields(blob):
    return g.parse_fields(g.decode_container(blob).payload)


def repack(raw, root):
    return g.encode_container(replace(g.decode_container(raw), payload=g.encode_fields(root)))


def timer(raw, name, seconds):

    def definition(title, period):
        return _m(1, _raw(1, title.encode()), f32(2, period), _v(3, 1))
    root = fields(raw)
    bucket = system._field(root, 12)
    need(all((x.number == 1 and system._field(x.children(), 1).data.decode() != name for x in bucket.children())), '重复计时器名或未知记录')
    row = definition(name, seconds)
    bucket.data += g.encode_fields([row])
    out = repack(raw, root)
    need(system._field(fields(out), 12).children().count(row) == 1, '全局计时器回读失败')
    return out


def graph_variable(raw, ident, name, kind):

    def declaration(title, tag, payload):
        return _m(6, _raw(2, title.encode()), _v(3, tag), _raw(4, payload))
    root = fields(raw)
    node_table = system._field(root, 10)
    contents = node_table.children()
    rec = graph._record(raw, ident)
    need(not any((f.number == 6 for f in rec.raw)), '已存在图变量声明')
    block = system._one((f for f in contents if f.number == 1 and f.children() == [_m(1, *rec.raw)]), '图记录')
    storage, tag = graph._GENERIC[kind]
    default = {6: _raw(1, b''), 3: _v(1, 0), 5: f32(1, 0.0), 4: _v(1, 0), 20: _v(1, 0)}[tag]
    zero = g.encode_fields([_v(1, storage), _v(2, 1), _m(4, _v(1, 1), _m(100, _v(1, tag))), _m(100 + storage, default)])
    need(system._field(g.parse_fields(zero), 1, 0).value == storage and graph.edges._slot_server_type(g.parse_fields(zero)) == tag, '图变量默认值的存储类型或声明与端口不一致')
    var = declaration(name, tag, zero)
    block.data = g.encode_fields([_m(1, *rec.raw, var)])
    node_table.data = g.encode_fields(contents)
    out = repack(raw, root)
    need(graph._record(out, ident).raw == [*rec.raw, var], '图变量回读不符')
    return out


def structure(raw, name, labels, values):
    import node_build_struct as ns
    typ = dict(id=(16448 << 16) + 1, name=name, fields=[dict(name=k, default=x) for k, x in zip(labels, values)])
    ns._type(typ)
    need(not any((f.number in (2, 5, 6) and f.data for f in graph._table(raw))), '请先合并已有结构体、信号或自定义节点')
    need(not any((n.definition_id in range(ns.START, ns.START + 3) for rec in graph.ng.read_level_table(raw)[0].records for n in rec.nodes)), '已有同号动态节点')
    out = ns._register(raw, typ, 20000)
    actual = graph._table(out)
    expected = [ns._definition(typ, role, 20000) for role in range(3)] + [ns._directory(typ)]
    need(all((actual.count(v) == 1 for v in expected)), '自定义节点或结构体回读不符')
    need(any((m.group == 4100 and m.member_id == typ['id'] for t in system._tabs(out) for m in t.members)), '结构体页签不符')
    return out
