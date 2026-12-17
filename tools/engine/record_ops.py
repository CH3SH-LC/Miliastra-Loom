from __future__ import annotations
from contracts import load, pairs
from hashlib import sha256
import gil_container as g
import system_ops as s
ACTION = 'record.rename'
OPS = {'record.rename': {'description': '只改超限默认外围表中现有名称。kind 可选 '
                                  'achievement、ultimate、leaderboard、scoreGroup。不会开启系统、设置成就门槛、调整榜单或写入在线进度。',
                   'required': ['kind', 'id', 'name'],
                   'optional': []}}
_NAMES = {'scoreGroup': ((2, 501, 502), 1, '默认计分组'), 'ultimate': ((3, 3), 2, '默认极致成就'), 'achievement': ((3, 4, 2), 1, '默认成就'), 'leaderboard': ((4, 3, 4), 1, '默认排行榜')}
_BASE = '5e66ef84a6cbca6c4bbfc1cfeaa55da48b0b49a6bf2dbd17889c162fe0adb9a3'


def _rename(raw, path, name):
    fields = g.parse_fields(raw)
    k = path[0]
    body = name.encode('utf8') if len(path) == 1 else _rename(s._field(fields, k).data, path[1:], name)
    return s._edit(fields, k, body)


def _read(raw):
    rows = []
    normalized = raw
    for kind, (path, id_field, default) in _NAMES.items():
        fields = g.parse_fields(raw)
        for k in path[:-1]:
            fields = s._field(fields, k).children()
        title = s._field(fields, path[-1]).data.decode('utf8')
        ident = s._field(fields, id_field, g.WIRE_VARINT).value
        rows.append(dict(kind=kind, id=ident, name=title, fieldPath=[25, *path], nameOnly=True, runtimeVerified=False))
        normalized = _rename(normalized, path, default)
    s._require(sha256(normalized).hexdigest() == _BASE, '外围表非已核对的默认结构')
    return rows


def _supported(root):
    version = g._all(root, 43)
    return not g._all(root, 42) and len(version) == 1 and (version[0].data or b'').startswith(b'7.2.')


def inspect(data):
    root = g.parse_fields(s._payload(data))
    if not _supported(root) or not g._all(root, 25):
        return []
    try:
        return _read(s._field(root, 25).data)
    except ValueError:
        from persistence_ops import normalize_names
        try:
            return _read(normalize_names(s._field(root, 25).data))
        except ValueError:
            return [dict(unsupportedShape=True, runtimeVerified=False)]


def apply(data, op):
    s._require(set(op) == {'op', 'kind', 'id', 'name'} and op['op'] == ACTION, '外围记录改名参数不符')
    kind, key, name = (op['kind'], op['id'], op['name'])
    s._require(isinstance(kind, str) and kind in _NAMES and (type(key) is int), '外围记录类型或编号无效')
    s._require(isinstance(name, str) and name.strip() == name and name.isprintable() and (0 < len(name.encode('utf-16-le')) <= 40), '仅支持 1–20 个 UTF-16 单元的可打印名称')
    root = g.parse_fields(s._payload(data))
    s._require(_supported(root), '仅支持 7.2 超限关卡')
    raw = s._field(root, 25).data
    before = _read(raw)
    target = s._one((r for r in before if r['kind'] == kind and r['id'] == key), '外围记录')
    s._require(target['name'] != name, '名称未变化')
    updated = _rename(raw, _NAMES[kind][0], name)
    out = s._wrap(s._edit(root, 25, updated))
    expected = dict(target, name=name)
    s._require(inspect(out) == [expected if row is target else row for row in before], '外围记录读回不符')
    return (out, expected)
