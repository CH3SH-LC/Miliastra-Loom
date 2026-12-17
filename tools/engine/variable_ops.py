from __future__ import annotations
from contracts import load, pairs
import math
import struct
from dataclasses import replace
import entity_edit as ee
import entity_geometry as eg
import gil_container as g
OPS = {'entity.variables': {'description': '在关卡实体或已有变量组件的动态物件上按名称批量声明变量。支持 '
                                     'int（0..2147483647）、bool、float（至多四位小数）、string、intList、boolList、floatList、stringList '
                                     '和 configId（正整数，仅编码，不检查资源）。update 为 true '
                                     '时只改同名同型变量的初值。节点图须使用同一实体及变量名。',
                      'required': ['id', 'variables'],
                      'optional': ['update']}}
_TYPES = {'int': 3, 'bool': 4, 'float': 5, 'string': 6, 'intList': 8, 'boolList': 9, 'floatList': 10, 'stringList': 11, 'configId': 20}
_NAMES = {n: key for key, n in _TYPES.items()}


def _num(number, value):
    return g.Field(number, g.WIRE_VARINT, value=value)


def _bytes(number, raw):
    return g.Field(number, g.WIRE_LENGTH, data=raw)


def _msg(number, fields):
    return _bytes(number, g.encode_fields(fields))


def _one(fields, n, wire=g.WIRE_LENGTH):
    matches = [f for f in fields if f.number == n]
    if len(matches) != 1 or matches[0].wire_type != wire:
        raise ValueError(f'变量结构不明确，缺少唯一的字段 {n}')
    return matches[0]


def _slot(record):
    found = []
    for i, field in enumerate(record.fields):
        if field.number != 7:
            continue
        wrapper = field.children()
        if not any((f.number == 1 and f.value == 1 for f in wrapper)):
            continue
        _one(wrapper, 1, g.WIRE_VARINT)
        if _one(wrapper, 2, g.WIRE_VARINT).value != 1:
            raise ValueError('变量组件标记无法识别')
        found.append((i, wrapper, _one(wrapper, 11).children()))
    if len(found) != 1:
        raise ValueError('需要唯一的实体变量组件，静态物件须先转为有此组件的动态物件')
    return found[0]


def _validate(kind, value):
    if kind.endswith('List'):
        if type(value) is not list:
            raise ValueError(f'{kind} 需要数组')
        return [_validate(kind[:-4], v) for v in value]
    if kind == 'string':
        if type(value) is not str or '\x00' in value or len(value) > 1000:
            raise ValueError('字符串须在 1000 字符以内且不能含空字符')
    elif kind == 'bool':
        if type(value) is not bool:
            raise ValueError('bool 需要布尔值')
    elif kind == 'float':
        try:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('float 须为有限数值，最多四位小数')
            rounded = round(value, 4)
            stored = struct.unpack('<f', struct.pack('<f', rounded))[0]
            if value != rounded and value != stored:
                raise ValueError('float 须为有限数值，最多四位小数')
            return stored
        except (OverflowError, struct.error):
            raise ValueError('float 超出范围') from None
    elif kind == 'int':
        if type(value) is not int or not 0 <= value <= 2147483647:
            raise ValueError('int 暂支持 0..2147483647 的整数')
    elif kind == 'configId':
        if type(value) is not int or not 1 <= value <= 4294967295:
            raise ValueError('configId 需要正的 32 位整数')
    return value


def _body(kind, value):
    if kind == 'configId':
        return [_msg(1, [_num(1, 1), _num(2, value)])]
    if not value:
        return []
    if kind in ('int', 'bool'):
        return [_num(1, int(value))]
    if kind == 'string':
        return [_bytes(1, value.encode('utf-8'))]
    if kind == 'float':
        return [g.Field(1, g.WIRE_32BIT, value=struct.unpack('<I', struct.pack('<f', value))[0])]
    if kind == 'stringList':
        return [_bytes(1, x.encode('utf-8')) for x in value]
    if kind == 'floatList':
        return [_bytes(1, struct.pack(f'<{len(value)}f', *value))]
    return [_bytes(1, b''.join((g.write_varint(int(v)) for v in value)))]


def _entry(name, kind, value):
    vt = _TYPES[kind]
    descriptor = [_num(1, vt), _bytes(2, b'')]
    typed = [_num(1, vt), _msg(2, descriptor), _msg(10 + vt, _body(kind, value))]
    return _msg(1, [_bytes(2, name.encode('utf-8')), _num(3, vt), _msg(4, typed), _num(5, 1), _msg(6, descriptor)])


def _unpack(kind, body):
    if kind == 'stringList':
        return [f.text() for f in body]
    if kind == 'string':
        return _one(body, 1).text() if body else ''
    if kind == 'configId':
        return _one(_one(body, 1).children(), 2, g.WIRE_VARINT).value
    if kind == 'float':
        bits = _one(body, 1, g.WIRE_32BIT).value if body else 0
        return struct.unpack('<f', struct.pack('<I', bits))[0]
    if kind in ('bool', 'int'):
        n = _one(body, 1, g.WIRE_VARINT).value if body else 0
        return bool(n) if kind == 'bool' else n
    raw = _one(body, 1).data if body else b''
    if kind == 'floatList':
        if len(raw) % 4:
            raise ValueError('浮点数列表长度有误')
        return list(struct.unpack(f'<{len(raw) // 4}f', raw))
    pos, result = (0, [])
    while pos < len(raw):
        n, pos = g._read_varint(raw, pos)
        result.append(bool(n) if kind == 'boolList' else n)
    return result


def _read(field):
    fields = field.children()
    name = _one(fields, 2).text()
    vt = _one(fields, 3, g.WIRE_VARINT).value
    kind = _NAMES.get(vt)
    unknown = {'name': name, 'typeId': vt, 'editable': False}
    if kind is None:
        return unknown
    try:
        body = _one(_one(fields, 4).children(), 10 + vt).children()
        value = _validate(kind, _unpack(kind, body))
        if _entry(name, kind, value) != field:
            return unknown
    except (ValueError, struct.error):
        return unknown
    return {'name': name, 'type': kind, 'value': value}


def inspect_entity(record):
    try:
        _, _, items = _slot(record)
        return [_read(item) for item in items if item.number == 1]
    except ValueError:
        return []


def _supported(record):
    return type(record.tag) is int and (record.tag == 10003004 or 20000000 <= record.tag < 21000000) and all((sum((f.number == n for f in record.fields)) == 1 for n in (1, 2, 8))) and (record.ref == {1: record.tag, 2: 1})


def has_slot(record):
    try:
        if not _supported(record):
            return False
        _slot(record)
        return True
    except ValueError:
        return False


def _target(blob, key):
    matches = [r for r in eg.read_entity_records_blob(blob) if r.entity_id == key]
    if len(matches) != 1:
        raise ValueError('实体不存在或 ID 不唯一')
    record = matches[0]
    if not _supported(record):
        raise ValueError('仅支持关卡实体和直接引用物件，禁止改写需同步模板的实体')
    return record


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    if type(op) is not dict or set(op) - {'op', 'id', 'variables', 'update'} or op.get('op') != 'entity.variables':
        raise ValueError('未知自定义变量操作或参数')
    key, batch, update = (op.get('id'), op.get('variables'), op.get('update', False))
    if type(key) is not int or key <= 0 or type(update) is not bool:
        raise ValueError('id 需为实体 ID，update 需为布尔值')
    if type(batch) is not list or not 1 <= len(batch) <= 500:
        raise ValueError('variables 需要 1..500 条声明')
    record = _target(data, key)
    slot, wrapper, entries = _slot(record)
    current = {}
    for i, field in enumerate(entries):
        if field.number != 1:
            continue
        parsed = _read(field)
        token = parsed['name'].casefold()
        if token in current:
            raise ValueError('现有变量名称不唯一')
        current[token] = (i, parsed)
    if not update and len(current) + len(batch) > 500:
        raise ValueError('单个实体自定义变量数量上限为 500')
    expected, names = ({}, set())
    for item in batch:
        if type(item) is not dict or set(item) != {'name', 'type', 'value'}:
            raise ValueError('每个变量须且只能提供 name、type、value')
        name, kind = (item['name'], item['type'])
        if type(name) is not str or not name.strip() or len(name) > 1000 or any((c in name for c in '\x00\r\n')):
            raise ValueError('变量名须为非空单行字符串，最多 1000 字符')
        if type(kind) is not str or kind not in _TYPES:
            raise ValueError(f'变量类型仅支持 {list(_TYPES)}')
        value = _validate(kind, item['value'])
        token = name.casefold()
        if token in names or (token in current) != update:
            raise ValueError(f'变量 {name} 重名或更新目标不存在')
        names.add(token)
        encoded = _entry(name, kind, value)
        if update:
            i, old = current[token]
            if name != old['name'] or kind != old.get('type'):
                raise ValueError('只能更新同名同型且格式明确的变量')
            entries[i] = encoded
        else:
            entries.append(encoded)
        expected[name] = {'name': name, 'type': kind, 'value': value}
    fields = list(record.fields)
    fields[slot] = _msg(7, [_msg(11, entries) if f.number == 11 else f for f in wrapper])
    container = ee._level_payload(data)
    roots = g.parse_fields(container.payload)
    at = ee._table_field(roots)
    table = _one(roots, 5).children()
    table[record.index] = _msg(1, fields)
    roots[at] = _msg(5, table)
    result = g.encode_container(replace(container, payload=g.encode_fields(roots)))
    if result == data:
        raise ValueError('变量初值没有变化')
    after = _target(result, key)
    seen = {v['name']: v for v in inspect_entity(after)}
    if _slot(after)[2] != entries or any((seen.get(n) != v for n, v in expected.items())):
        raise ValueError('自定义变量读回不符')
    return (result, {'id': key, 'update': update, 'total': len(seen), 'variables': [seen[n] for n in expected]})
