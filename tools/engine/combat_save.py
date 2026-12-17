from __future__ import annotations
import struct
from itertools import count
import gil_container as gil
import graph_ops as g
from graph_ops import _m, _v, _text, _raw, dv
import system_ops as sysops
SCALARS = {'guid': 2, 'int': 3, 'bool': 4, 'float': 5, 'string': 6, 'vector3': 12, 'factionId': 17, 'configId': 20, 'prefabId': 21}
LISTS = {7: 2, 8: 3, 9: 4, 10: 5, 11: 6, 15: 12, 24: 17, 22: 20, 23: 21}
KINDS = {**SCALARS, **{name + '[]': n for n, base in LISTS.items() for name, k in SCALARS.items() if base == k}}
TYPES = {v: k for k, v in KINDS.items()}
STORAGE = {2: 1, 3: 2, 4: 6, 5: 4, 6: 5, 12: 7, 17: 1, 20: 1, 21: 1}
ROLES = ('拼装结构体', '拆分结构体', '修改结构体')


def demand(test, message):
    if not test:
        raise ValueError(message)


def child(f, n):
    return sysops._field(f.children(), n)


def numeric(f, n):
    return dv.num(f.children(), n, 0)


def scalar(k, raw):
    if k == 12:
        demand(isinstance(raw, list) and len(raw) == 3, '三维向量须提供三个坐标')
        return [g._number(x) for x in raw]
    if k == 6:
        demand(type(raw) is str and raw.isprintable() and (len(raw) <= 256), '字符串限 256 个可打印字符')
        return raw
    if k == 4:
        return g._scalar('bool', raw)
    if k == 5:
        return g._number(raw)
    if k == 3:
        return g._scalar('int', raw)
    return g._integer(raw, TYPES[k], 0, 4294967295)


def normalize(field):
    g._keys(field, ('name', 'type', 'default'))
    demand(field['type'] in KINDS, '不支持的存档成员类型')
    k = KINDS[field['type']]
    val = field['default']
    if k in LISTS:
        demand(isinstance(val, list) and 1 <= len(val) <= 128, '定长列表以默认项的数量表示容量，一次写入 1 至 128 项')
        val = [scalar(LISTS[k], x) for x in val]
    else:
        val = scalar(k, val)
    return dict(name=field['name'], type=TYPES[k], default=val)


def fp32(n, x):
    return gil.Field(n, 5, value=struct.unpack('<I', struct.pack('<f', x))[0])


def from_float(x):
    return struct.unpack('<f', struct.pack('<I', x))[0]


def vec(v):
    return _m(1, *(fp32(i, x) for i, x in enumerate(v, 1) if x))


def u64(n):
    return n & (1 << 64) - 1


def typed_id(n):
    return _m(1, *([_v(2, n)] if n else []))


def value_field(k, val):
    n = k + 10
    if k in (2, 3, 4, 17):
        return _m(n, *([_v(1, u64(val))] if val else []))
    if k == 5:
        return _m(n, *([fp32(1, val)] if val else []))
    if k == 6:
        return _m(n, *([_text(1, val)] if val else []))
    if k == 12:
        return _m(n, vec(val))
    if k in (20, 21):
        return _m(n, typed_id(val))
    if k in (7, 8, 9, 24):
        return _m(n, _raw(1, b''.join((gil.write_varint(u64(x)) for x in val))))
    if k == 10:
        return _m(n, _raw(1, struct.pack(f'<{len(val)}f', *val)))
    if k in (11, 15, 22, 23):
        return _m(n, *(_text(1, x) if k == 11 else vec(x) if k == 15 else typed_id(x) for x in val))
    raise ValueError('没有该类型的存档编码')


def decode_default(k, row):
    items = gil._all(row.children(), 1)

    def unpack(x):
        if k in (12, 15):
            return [from_float(next((q.value for q in x.children() if q.number == i), 0)) for i in (1, 2, 3)]
        if k in (20, 21, 22, 23):
            return numeric(x, 2)
        if k in (6, 11):
            return x.data.decode('utf-8')
        if k == 5:
            return from_float(x.value)
        if k == 4:
            return bool(x.value)
        return x.value - (1 << 64) if k == 3 and x.value >= 1 << 63 else x.value
    if k in (7, 8, 9, 10, 24):
        raw = child(row, 1).data
        if k == 10:
            return list(struct.unpack(f'<{len(raw) // 4}f', raw))
        out = []
        pos = 0
        while pos < len(raw):
            x, pos = gil._read_varint(raw, pos)
            if k == 8 and x >= 1 << 63:
                x -= 1 << 64
            out.append(bool(x) if k == 9 else x)
        return out
    if k in LISTS:
        return [unpack(x) for x in items]
    return unpack(items[0]) if items else {4: False, 5: 0.0, 6: ''}.get(k, 0)


def member(index, spec):
    k = KINDS[spec['type']]
    kind = [_v(1, k), _m(2)]
    value = _m(3, _v(1, k), _m(2, *kind), value_field(k, spec['default']))
    return _m(3, _m(1, *kind), value, _text(5, spec['name']), _text(501, spec['name']), _v(502, k), _v(503, index))


def read_member(x):
    k = numeric(x, 502)
    demand(k in TYPES, '存档成员类型不支持')
    name = g._string(x.children(), 501)
    demand(name == g._string(x.children(), 5), '字段名称镜像不同')
    demand(numeric(child(x, 1), 1) == numeric(child(x, 3), 1) == k, '字段类型镜像不同')
    return dict(name=name, type=TYPES[k], default=decode_default(k, child(child(x, 3), k + 10)))


def directory(spec):
    members = [member(i, x) for i, x in enumerate(spec['fields'], 1)]
    body = [_v(1, spec['id']), _v(2, 2), *members, _text(501, spec['name']), _v(502, 1), _v(503, 2)]
    return _m(6, _m(1, *body), _m(2, *body), _v(3, 2), *([_v(4, len(members))] if members else []))


def read_directory(row):
    body = child(row, 1)
    demand(body.data == child(row, 2).data and numeric(body, 2) == 2, '要求局内存档结构体双镜像')
    fields = gil._all(body.children(), 3)
    demand(len(fields) == numeric(row, 4) and [numeric(x, 503) for x in fields] == list(range(1, len(fields) + 1)), '存档成员顺序或数量不符')
    return dict(id=numeric(body, 1), name=g._string(body.children(), 501), fields=[read_member(x) for x in fields])


def payload(k, n=4):
    if k in LISTS:
        return _m(n, _v(1, 10002), _v(3, k), _v(4, k), _m(102, payload(LISTS[k], 1)))
    return _m(n, _v(1, STORAGE[k]), _v(3, k), _v(4, k), *([_m(101, _v(1, 1))] if k == 4 else []))


def definition(spec, role, node_id, pin_ids):
    ports = []

    def ref(n):
        return _m(n, _v(1, 10001), _v(2, 20000), _v(3, 22001), _v(5, node_id))

    def port(kind, index, name, body, marker=None):
        details = [_text(1, name)] if name else []
        if index is not None:
            details += [_v(2, 1), _raw(3, g._compiler()._graph_pin_sig(kind, index))]
        details.append(body)
        if marker:
            details.append(_m(5, _v(1, marker)))
        ports.append(_m(kind + 99, *details, _v(8, next(pin_ids))))
    typ = _m(4, _v(1, 10001), _v(3, 25), _v(4, 25), _m(104, _v(2, spec['id'])))
    if role == 2:
        port(1, 0, '', _m(4))
        port(2, 0, '', _m(4))
    if role:
        port(3, 0, spec['name'], typ, 13)
    if role == 2:
        port(3, None, '修改对象', _m(4), 16)
    for ix, x in enumerate(spec['fields']):
        data = payload(KINDS[x['type']])
        if role == 2:
            port(3, ix * 2 + 1, x['name'], data, 15)
            port(3, ix * 2 + 2, '是否设置_' + x['name'], _m(4, _v(1, 6), _v(4, 4), _m(101, _v(1, 1))), 14)
        else:
            port(3 + role, ix, x['name'], data)
    if role == 0:
        port(4, 0, spec['name'], typ, 13)
    return _m(2, _m(1, _m(4, ref(1), ref(2), _m(4)), *ports, _m(107, _v(1, 1003 + role), _m(104 + role, _v(1, spec['id']))), _text(200, ROLES[role]), _v(203, 1 if role == 2 else 5), _v(204, 3 if role == 2 else 4)))


def inventory(blob):
    tab = g._table(blob)
    result = []
    for row in gil._all(tab, 6):
        if numeric(child(row, 1), 2) != 2:
            continue
        rec = read_directory(row)
        roles = {}
        for raw in gil._all(tab, 2):
            obj = child(raw, 1)
            for dynamic in gil._all(obj.children(), 107):
                role = numeric(dynamic, 1) - 1003
                if role not in range(3) or numeric(child(dynamic, 104 + role), 1) != rec['id']:
                    continue
                demand(role not in roles, '重复的存档节点角色')
                head = child(obj, 4)
                demand(child(head, 1).data == child(head, 2).data, '存档节点镜像不符')
                roles[role] = numeric(child(head, 1), 5)
        rec['nodeIds'] = {ROLES[i]: n for i, n in sorted(roles.items())}
        result.append(rec)
    return result


def generate(blob, args):
    used_ids = set()
    used_names = set()
    pin_start, node_start = (161, 1610612761)
    table = g._table(blob)
    for old in gil._all(table, 6):
        for part in (1, 2):
            data = child(old, part)
            used_ids.add(numeric(data, 1))
            used_names.add(g._string(data.children(), 501))
    for raw in gil._all(table, 2):
        data = child(raw, 1)
        header = child(data, 4)
        for ix in (1, 2):
            node_start = max(node_start, numeric(child(header, ix), 5) + 1)
        for port in data.children():
            if port.number in (100, 101, 102, 103, 104, 105, 106):
                pin_start = max(pin_start, numeric(port, 8) + 1)
    for tab in sysops._tabs(blob):
        for m in tab.members:
            used_ids.add(m.member_id)
    demand(node_start + 3 * len(args['structures']) <= 1879048192 and pin_start < 2147418112, '动态节点或端口编号不可继续分配')
    pin_ids = count(pin_start)
    extra, rows, checks = ([], [], [])
    for i, raw in enumerate(args['structures']):
        key, name = (raw['id'], raw['name'])
        demand(key not in used_ids and name not in used_names, '存档结构体名称或编号已存在')
        used_ids.add(key)
        used_names.add(name)
        fields = [normalize(x) for x in raw['fields']]
        names = [v['name'] for v in fields]
        demand(len(set(names)) == len(names) and name not in names, '成员与结构体名称须互不重复')
        spec = dict(id=key, name=name, fields=fields)
        created = {}
        for role in range(3):
            node_id = node_start + 3 * i + role
            extra.append(definition(spec, role, node_id, pin_ids))
            created[ROLES[role]] = node_id
        rows.append(directory(spec))
        checks.append(dict(**spec, nodeIds=created))
    container = gil.decode_container(blob)
    top = gil.parse_fields(container.payload)
    ti = g.ng._table_index(top)
    items = list(table)
    for batch, field in [(extra, 2), (rows, 6)]:
        index = next((n for n, v in enumerate(items) if v.number > field), len(items))
        items[index:index] = batch
    top[ti] = _m(10, *items)
    result = g.ng._rebuild(container, gil.encode_fields(top))
    actual = g._table(result)
    demand(list(actual) == items, '存档表的其他记录发生变化')
    emitted = [x for x in inventory(result) if x['id'] in {v['id'] for v in checks}]
    demand(emitted == checks and all((actual.count(n) == 1 for n in extra)), '存档结构体或拼装、拆分、修改声明读回不符')
    return (result, dict(structures=emitted, addedDefinitions=len(extra), addedDirectories=len(rows), saveTemplateWritten=False, playerVariableWritten=False, editorStep='在局内存档管理中把新结构体加入模板，设置列表长度，选择当前模板，按同名玩家变量读写。'))
