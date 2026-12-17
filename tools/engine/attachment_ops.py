from __future__ import annotations
from contracts import load, pairs
import action_ops
import entity_component_copy as components
import entity_geometry as geometry
import gil_container as g
import skill_ops
import system_ops as system
import template_edit
import world_ops
from ui_ops import _int, _msg, _replace_path
SOCKET = 'entity.attachSnap'
OPS = {'entity.attachSnap': {'description': '给动态物件装吸附跟随组件。挂接点和偏移由 668 指定。类型默认值 0、分支 11，需在游戏中核实吸附与骨骼跟随。',
                       'required': ['entityId'],
                       'optional': []},
 'skill.toolStroke': {'description': '7.2 角色挥动 1001，不生成动作自带的临时右手道具。由外部场景工具提供手持模型。',
                      'required': ['id', 'graphId', 'hitMs', 'cooldownSeconds'],
                      'optional': []}}


def _part():
    return _msg(7, _int(1, 9), _int(2, 1), _msg(19, _msg(3), _msg(4), _int(5, 1200), _int(6, 1100), _msg(7, _msg(11))))


def inspect(entity):
    indexes = components.wrapper_indices(entity.fields, 7, 9)
    if len(indexes) == 1 and entity.fields[indexes[0]] == _part():
        return dict(entityId=entity.entity_id, space=1200, followType=1100, trackingType=0, trackingBranch=11, runtimeVerified=False)
    return None


def _attach(data, ident):
    root = g.parse_fields(g.decode_container(data).payload)
    system._require(not g._all(root, 42) and system._field(root, 43).data.startswith(b'7.2.'), '吸附跟随只用于 7.2 超限')
    before = geometry.read_entity_records_blob(data)
    records = {r.entity_id: r for r in before}
    obj = world_ops._object(records, ident)
    system._require(len(records) == len(before) and (not world_ops._static_flag(obj)) and (not components.wrapper_indices(obj.fields, 7, 9)), '需要无跟随组件的独立动态物件')
    part = _part()
    changed, _ = components._append_wrapper(data, ident, 7, 9, part)
    expected = obj.fields.copy()
    expected.insert(components.group_indices(expected, 7)[-1] + 1, part)
    actual = geometry.read_entity_records_blob(changed)
    system._require([r.entity_id for r in actual] == list(records) and all((r.fields == (expected if r.entity_id == ident else records[r.entity_id].fields) for r in actual)), '吸附跟随回读发现额外修改')
    info = inspect(next((e for e in actual if e.entity_id == ident)))
    system._require(info is not None, '缺少吸附跟随组件')
    return (changed, info)


def _stroke(data, op):
    ident = op['id']
    motion, detail = action_ops.apply(data, dict(op, op=action_ops.ACTION, animationId=1001, timelineVersion=260128, editorValidated=True))
    root = g.parse_fields(system._payload(motion))
    template, = [r for r in template_edit.read_templates(motion) if r.template_id == ident]
    parts, _, _ = skill_ops._parts(root, system._tabs(motion), template)
    fields = parts[35].children()
    axis = action_ops._path(fields, 45, 1)
    system._require(len(g._all(axis, 7)) == 1 and len(detail['props']) == 1 and (detail['props'][0]['socket'] == 'GI_WeaponR'), '默认右手事件结构变化')
    cleaned = _msg(1, *(v for v in axis if v.number != 7))
    part = _msg(4, *_replace_path(fields, [45, 1], cleaned))
    changed = action_ops._write(root, ident, {35: part})
    result, = [s for s in action_ops.inspect(changed) if s['id'] == ident]
    system._require(result == dict(detail, props=[], eventIds=detail['eventIds'][:-1]) and result['linked'] and result['graphFound'], '挥动片段回读不符')
    return (changed, result)


def apply(data, op):
    key = op.get('op')
    if key not in OPS or set(op) != {'op', *OPS[key]['required']}:
        raise ValueError('手持动作参数不完整')
    if key == SOCKET:
        return _attach(data, system._uint(op['entityId'], '物件编号'))
    return _stroke(data, op)
