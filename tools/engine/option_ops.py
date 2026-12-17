from __future__ import annotations
import world_ops as world
import entity_component_copy as copy
import entity_geometry as eg
import gil_container as g
OPS = {'entity.options': {'description': '为超限动态物件添加原生交互选项。使用以物件为中心的 2 米球形范围。labels 提供 1–4 个不同的中文显示文本，每条至多 47 个 '
                                   'UTF-16 单元。按照列表顺序从 1 编号。给同一物件挂载 logic.when 事件 307，通过事件输出 2 '
                                   '读取玩家选项。仅新增，不覆盖已有组件。',
                    'required': ['entityId', 'labels'],
                    'optional': []},
 'entity.attachMover': {'description': '仅给默认动态物件添加空的基础运动器组件，供运行时节点添加运动。请放在物件创建之后、挂载节点图之前。不预设轨迹，不移动物件。组件结构源于 '
                                       '7.2 存档格式，实际运动效果待验证。',
                        'required': ['entityId'],
                        'optional': []}}


def _int(n, value):
    return g.Field(n, g.WIRE_VARINT, value=value)


def _text(n, value):
    return g.Field(n, g.WIRE_LENGTH, data=value.encode('utf-8'))


def _msg(n, *fields):
    return g.Field(n, g.WIRE_LENGTH, data=g.encode_fields(fields))


def _component(labels):
    if type(labels) is not list or not 1 <= len(labels) <= 4:
        raise ValueError('交互选项须为 1–4 个显示文本')
    sphere = _msg(12, _msg(1), g.Field(2, g.WIRE_32BIT, value=1073741824))
    area = _msg(1, _int(1, 1), sphere, _text(502, '区域1'), _int(503, 1))
    items = []
    for index, label in enumerate(labels, 1):
        if type(label) is not str or not label.isprintable() or (not label.strip()) or (not any(('㐀' <= ch <= '鿿' for ch in label))) or (len(label.encode('utf-16-le')) > 94):
            raise ValueError('选项须含可见中文且不超过 47 个 UTF-16 单元')
        first = [_int(3, 1)] if index == 1 else []
        items.append(_msg(2, _int(1, index), _text(2, label), *first, _int(4, 1), _int(5, 1), _msg(6), _text(503, f'{label}  序号: {index}'), _int(504, index)))
    if len(set((s.strip() for s in labels))) != len(labels):
        raise ValueError('选项显示文本必须不同')
    return _msg(7, _int(1, 17), _int(2, 1), _msg(27, area, *items))


def _mover_slot():
    return _msg(7, _int(1, 4), _int(2, 1), _msg(14))


def inspect_options(record):
    found = copy.wrapper_indices(record.fields, 7, 4)
    result = {'emptyBasicMover': True} if len(found) == 1 and record.fields[found[0]] == _mover_slot() else {}
    return {**result, **_read_choices(record)}


def _read_choices(record):
    positions = copy.wrapper_indices(record.fields, 7, 17)
    if len(positions) != 1:
        return {}
    field = record.fields[positions[0]]
    try:
        body, = g._all(field.children(), 27)
        labels = []
        for item in g._all(body.children(), 2):
            text, = g._all(item.children(), 2)
            labels.append(text.text())
        if field != _component(labels):
            return {}
    except (ValueError, TypeError, UnicodeError):
        return {}
    return {'optionLabels': labels, 'optionRadius': 2.0}


def _mover_target_is_static(record):
    slots = copy.wrapper_indices(record.fields, 7, 17)
    if not slots:
        return world._static_flag(record)
    if len(slots) != 1 or not _read_choices(record):
        raise ValueError('运动器目标含未知交互选项')
    from dataclasses import replace
    original = replace(record, fields=[f for i, f in enumerate(record.fields) if i != slots[0]], components=[c for c in record.components if (c.group, c.kind) != (7, 17)])
    return world._static_flag(original)


def apply(data, op):
    action = op.get('op')
    if action not in OPS or set(op) != {'op', *OPS[action]['required']}:
        raise ValueError('entity.options 接受 entityId 和 labels，entity.attachMover 仅接受 entityId')
    mover = action == 'entity.attachMover'
    kind, label = (4, '基础运动器') if mover else (17, '交互选项')
    if g._all(g.parse_fields(g.decode_container(data).payload), 42):
        raise ValueError(f'{label}仅支持超限关卡')
    before = eg.read_entity_records_blob(data)
    records = {r.entity_id: r for r in before}
    if len(records) != len(before):
        raise ValueError('关卡实体编号重复')
    obj = world._object(records, op['entityId'])
    if copy.wrapper_indices(obj.fields, 7, kind):
        raise ValueError(f'物件已有{label}，拒绝覆盖')
    is_static = _mover_target_is_static(obj) if mover else world._static_state(obj)
    if is_static:
        raise ValueError(f'{label}需要动态物件')
    field = _mover_slot() if mover else _component(op['labels'])
    changed, info = copy._append_wrapper(data, obj.entity_id, 7, kind, field)
    after = eg.read_entity_records_blob(changed)
    expected = obj.fields.copy()
    expected.insert(copy.group_indices(expected, 7)[-1] + 1, field)
    if [r.entity_id for r in after] != [r.entity_id for r in before] or any((r.fields != (expected if r.entity_id == obj.entity_id else records[r.entity_id].fields) for r in after)):
        raise ValueError(f'{label}写入后出现非预期实体改动')
    result = inspect_options(next((r for r in after if r.entity_id == obj.entity_id)))
    if mover:
        if result.get('emptyBasicMover') is not True or result.get('optionLabels') != _read_choices(obj).get('optionLabels'):
            raise ValueError('空基础运动器读回不一致')
        return (changed, {'entityId': obj.entity_id, 'runtimeVerified': False, **result, 'bytesAddedToEntity': info['bodyGrowthBytes']})
    if result.get('optionLabels') != op['labels']:
        raise ValueError('交互选项读回不一致')
    return (changed, {'entityId': obj.entity_id, 'event': 307, 'runtimeVerified': False, 'bytesAddedToEntity': info['bodyGrowthBytes'], **result})
