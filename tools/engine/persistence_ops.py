from __future__ import annotations
from contracts import load, pairs
import gil_container as g
import record_ops as records
import system_ops as s
from graph_ops import _m, _text, _v
ACTION = 'achievement.configure'
OPS = {'achievement.configure': {'description': '启用 7.2 超限现有普通成就 2，配置名称、说明和目标计数（1 至 '
                                          '10）。仅支持默认外围表及本操作生成的结构。不写玩家进度，房间和极致成就设置不变。',
                           'required': ['id', 'name', 'description', 'target'],
                           'optional': []}}


def _check(title, description, target):
    for value, limit in [(title, 20), (description, 32)]:
        s._require(isinstance(value, str) and value == value.strip() and value.isprintable() and (0 < len(value.encode('utf-16-le')) <= 2 * limit), f'成就文字为 1 至 {limit} 个可打印 UTF-16 单元')
    s._require(type(target) is int and 1 <= target <= 10, '成就目标计数仅支持 1 至 10')


def _table(raw, name, description=None, target=10):
    table = g.parse_fields(raw)
    section = s._field(table, 3).children()
    active = description is not None
    slot = _m(4, _v(1, 2), _text(2, name), _v(3, 1), *([_text(4, description)] if active else []), _v(6, target))
    parts = [*([_v(1, 1)] if active else []), _v(2, 1), s._field(section, 3), slot]
    return s._edit(table, 3, g.encode_fields(parts))


def normalize_names(raw):
    section = s._field(g.parse_fields(raw), 3).children()
    slot = s._field(section, 4).children()
    name = s._field(slot, 2).text()
    description = s._field(slot, 4).text()
    target = s._field(slot, 6, g.WIRE_VARINT).value
    _check(name, description, target)
    s._require(raw == _table(raw, name, description, target), '未知成就配置')
    normalized = _table(raw, name)
    records._read(normalized)
    return normalized


def _read(raw):
    section = s._field(g.parse_fields(raw), 3).children()
    slot = s._field(section, 4).children()
    active = bool(g._all(section, 1))
    if active:
        normalize_names(raw)
    else:
        records._read(raw)
    return dict(id=s._field(slot, 1, 0).value, name=s._field(slot, 2).text(), target=s._field(slot, 6, 0).value, description=s._field(slot, 4).text() if active else '', enabled=active, fieldPath=[25, 3, 4], runtimeVerified=False)


def inspect(data):
    root = g.parse_fields(s._payload(data))
    if not records._supported(root) or not g._all(root, 25):
        return []
    try:
        return [_read(s._field(root, 25).data)]
    except ValueError:
        return [dict(unsupportedShape=True, runtimeVerified=False)]


def apply(data, op):
    s._require(set(op) == {'op', *OPS[ACTION]['required']} and op['op'] == ACTION, '成就配置参数不符')
    s._require(type(op['id']) is int and op['id'] == 2, '仅支持普通成就 2')
    _check(op['name'], op['description'], op['target'])
    root = g.parse_fields(s._payload(data))
    s._require(records._supported(root), '仅支持 7.2 超限关卡')
    before = s._field(root, 25).data
    old = _read(before)
    after = _table(before, op['name'], op['description'], op['target'])
    s._require(after != before, '成就配置无变化')
    result = s._wrap(s._edit(root, 25, after))
    expected = dict(old, name=op['name'], description=op['description'], target=op['target'], enabled=True)
    s._require(inspect(result) == [expected], '成就配置读回不符')
    return (result, expected)
