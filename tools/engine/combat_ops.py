from __future__ import annotations
import gil_container as g
import ui_ops as ui
from ui_ops import _check, _int, _msg, _num, _one, _sub, _vec
ACTION = 'ui.interaction.create'
OPS = {'ui.interaction.create': {'description': '超限主布局添加原生交互事件按钮。玩家图 316 输出 3 与 index 比较。Z 使用选择值 26，pointer '
                                          '使用另一个有效选择值 1，按图标点击。不创建职业技能。需要实机确认键位和热区。',
                           'required': ['guid', 'name', 'index', 'binding', 'offset'],
                           'optional': ['parentGuid']}}
SELECTORS = {'pointer': 1, 'Z': 26}
PADS = {'pointer': 2, 'Z': 1}


def _button(guid, parent, index, name, binding, offset):
    scale = _msg(501, *(g.Field(k, g.WIRE_32BIT, value=1065353216) for k in (1, 2, 3)))

    def platform(i):
        side = 100 if i == 1 else 64
        rect = _msg(502, scale, _vec(502, [0, 1]), _vec(503, [0, 1]), _vec(504, offset), _vec(505, [side, side]), _vec(506, [0, 1]), _msg(508))
        return _msg(501, _int(501, i), rect) if i else _msg(501, rect)

    def component(header, kind, code, detail, tag):
        owner = _msg(504, _int(2, 1), _int(3, 8), _int(4, guid))
        return _msg(505, header, _int(501, kind), _int(502, code), _msg(503, detail, _int(501, tag), _int(502, code), _int(503, 1), owner))
    unbound = _int(501, 18446744073709551615)
    body = _msg(16, _int(501, 1), _int(502, 1), _int(503, 2), _int(504, 10001), _msg(509, unbound), _int(511, 1), _msg(512, unbound), _int(513, SELECTORS[binding]), _int(514, PADS[binding]))
    multi = _msg(12, *(platform(i) for i in range(4)), _int(502, 1), _int(504, 1))
    style = _msg(14, _msg(15), _int(501, 5))
    label = _msg(12, ui._string(501, name)) if name else _msg(12)
    return _msg(502, _int(501, guid), _msg(502, _msg(12, _int(501, index)), _int(501, 2), _int(502, 6)), _msg(502, _msg(11, _int(501, guid)), _int(501, 1), _int(502, 5)), _int(504, parent), _msg(505, label, _int(501, 2), _int(502, 15)), component(_msg(17), 7, 22, body, 7), component(_msg(11, _msg(12), _int(501, 2)), 1, 12, _msg(13, multi, _int(501, 2)), 4), component(style, 4, 23, style, 5))


def _index(ctrl):
    parts = [c.children() for c in g._all(ctrl.wrapper.children(), 502)]
    blocks = [p for p in parts if _num(p, 502, 0) == 6 and _num(p, 501, 0) == 2]
    if not blocks:
        return None
    return _num(_one(ui._unique(blocks, '控件索引'), 12).children(), 501)


def _info(ctrl):
    rows = ui._component(ctrl.wrapper.children(), 17)
    if not rows or not ctrl.custom:
        return None
    info = ui._unique(rows, '交互按钮').children()
    if (_num(info, 501, 0), _num(info, 502, 0)) != (7, 22):
        return None
    values = _one(_one(info, 503).children(), 16).children()
    if _num(values, 503, 0) != 2:
        return None
    row = ui._summary(ctrl)
    row.update(type='interactionEvent', index=_index(ctrl), event=316, eventOutput=3, selector=_num(values, 513, 0), controller=_num(values, 514, 0))
    return row


def inspect(data):
    result = []
    for ctrl in ui._tree(data)[2].values():
        try:
            row = _info(ctrl)
        except (ValueError, TypeError):
            continue
        if row:
            result.append(row)
    return result


def apply(data, op):
    required = set(OPS[ACTION]['required'])
    _check(op.get('op') == ACTION and required <= op.keys() and (not set(op) - required - {'op', 'parentGuid'}), '按钮参数不匹配')
    root, section, nodes = ui._tree(data)
    _check(nodes and (not g._all(root, 42)), '交互按钮仅支持完整超限布局')
    guid, index, name, binding = (op[k] for k in ('guid', 'index', 'name', 'binding'))
    _check(type(guid) is int and 1073741824 < guid < 1077936128 and (guid not in nodes), '按钮 GUID 无效或重复')
    _check(type(index) is int and 0 < index < 2147483648, '控件索引需要正整数')
    _check(isinstance(name, str) and name.strip() and name.isprintable(), '按钮名称无效')
    _check(isinstance(binding, str) and binding in SELECTORS, '仅支持指针或 Z 输入')
    offset = ui._vector('offset', op['offset'])
    _check(offset[0] >= 0 and offset[1] <= 0, '偏移从屏幕左上角起算')
    layout = ui._unique([c for c in nodes.values() if c.layout and (not c.parent) and (c.guid == op.get('parentGuid', c.guid))], '目标布局')
    for ctrl in nodes.values():
        if ctrl.parent != layout.guid:
            continue
        _check(_index(ctrl) != index, '同一布局的控件索引重复')
        row = _info(ctrl)
        _check(not row or (row['selector'] != SELECTORS[binding] and row['controller'] != PADS[binding]), '同一布局按键冲突')
    item = _button(guid, layout.guid, index, name, binding, offset)
    content = layout.wrapper.children()
    ids = _one(content, 503)
    packed = g.Field(503, g.WIRE_LENGTH, data=ids.data + g.write_varint(guid))
    updated = _sub(section, layout.wrapper, _msg(502, *_sub(content, ids, packed)))
    pos = max((i for i, f in enumerate(updated) if f.number == 502 and _num(f.children(), 504, 0) == layout.guid))
    updated.insert(pos + 1, item)
    payload = g.encode_fields(_sub(root, _one(root, 9), _msg(9, *updated)))
    out = g.encode_container(g.Container(g.SUBTYPE_LEVEL, payload))
    checked = ui._tree(out)[2]
    _check(checked.keys() == nodes.keys() | {guid} and checked[guid].wrapper == item, '控件读回失败')
    row = _info(checked[guid])
    _check(row and row['index'] == index and (row['selector'] == SELECTORS[binding]) and (row['rects']['keyboard']['offset'] == offset), '按钮索引、键位或偏移读回失败')
    return (out, row)
