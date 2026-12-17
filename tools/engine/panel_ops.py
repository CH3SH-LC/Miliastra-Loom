from __future__ import annotations
import gil_container as g
import ui_ops as ui
import combat_ops as co
ACTION = 'ui.bindIndex'
OPS = {'ui.bindIndex': {'description': '为超限布局内的自定义文本框登记控件索引。可用 384 按索引控制显隐。保留原有样式与平台位置。', 'required': ['guid', 'index'], 'optional': []}}


def _component(index):
    return ui._msg(502, ui._msg(12, ui._int(501, index)), ui._int(501, 2), ui._int(502, 6))


def _detail(ctrl):
    index = co._index(ctrl)
    if index is None or not ctrl.custom or (not ui._textbox(ctrl.wrapper.children())):
        return None
    return dict(guid=ctrl.guid, parentGuid=ctrl.parent, index=index, name=ctrl.name, type='text', runtimeVerified=False)


def inspect(data):
    root, _, nodes = ui._tree(data)
    if g._all(root, 42):
        return []
    return [info for ctrl in nodes.values() if (info := _detail(ctrl))]


def apply(data, op):
    ui._check(op.get('op') == ACTION and set(op) == {'op', 'guid', 'index'}, '控件索引参数不符')
    ident, index = (op['guid'], op['index'])
    root, section, nodes = ui._tree(data)
    ui._check(nodes and (not g._all(root, 42)), '仅支持完整的超限布局')
    ui._check(type(index) is int and 0 < index < 2147483648, '控件索引需要正整数')
    ui._check(type(ident) is int and ident in nodes, '控件编号不存在')
    ctrl = nodes[ident]
    parts = ctrl.wrapper.children()
    ui._check(ctrl.custom and (not ctrl.children) and ui._textbox(parts) and nodes[ctrl.parent].layout, '需要直接放在布局下的文本框')
    ui._check(co._index(ctrl) is None, '目标已登记控件索引')
    ui._check(all((co._index(item) != index for item in nodes.values() if item.parent == ctrl.parent)), '同一布局的控件索引重复')
    info = g._all(parts, 502)
    ui._check(len(info) == 1 and info[0] == ui._msg(502, ui._msg(11, ui._int(501, ident)), ui._int(501, 1), ui._int(502, 5)), '文本框的原始标识块不匹配')
    parts.insert(parts.index(info[0]), _component(index))
    new_widget = ui._msg(502, *parts)
    changed = ui._sub(section, ctrl.wrapper, new_widget)
    updated = ui._sub(root, ui._one(root, 9), ui._msg(9, *changed))
    result = g.encode_container(g.Container(g.SUBTYPE_LEVEL, g.encode_fields(updated)))
    checked = ui._tree(result)[2]
    ui._check(checked.keys() == nodes.keys() and checked[ident].wrapper == new_widget and (ui._summary(checked[ident]) == ui._summary(ctrl)), '控件属性未完整保留')
    details = _detail(checked[ident])
    ui._check(details and details['index'] == index, '索引读回不符')
    return (result, details)
