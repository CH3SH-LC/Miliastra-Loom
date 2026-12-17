from __future__ import annotations
import math
import re
import struct
from dataclasses import replace
import world_ops as world
import entity_component_copy as components
import entity_geometry as geometry
import gil_container as g
import launch_ops as launcher
from launch_ops import _float, _int, _msg
OPS = {'entity.attachCurrent': {'description': '超限动态物件增加固定朝向的角色弹射器。direction 为世界方向单位向量 '
                                         '[X,0,Z]。角色进入时加速，不改变地形水流。',
                          'required': ['entityId',
                                       'direction',
                                       'speed',
                                       'hold',
                                       'decay',
                                       'radius',
                                       'centerY'],
                          'optional': []}}


def _follow(delay):
    if type(delay) not in (int, float) or not 0.125 <= delay <= 3:
        raise ValueError('延时跟随仅支持 0.125 至 3 秒')
    tracking = _msg(7, _int(1, 2), _msg(12, _float(1, delay)))
    return _msg(7, _int(1, 9), _int(2, 1), _msg(19, _msg(3), _msg(4), _int(5, 1201), _int(6, 1101), tracking))


def _at(fields, number):
    value, = g._all(fields, number)
    return value


def _edit(field, path, new):
    if not path:
        return new
    rows = field.children()
    key = _at(rows, path[0])
    rows[rows.index(key)] = _edit(key, path[1:], new)
    return replace(field, data=g.encode_fields(rows))


def _current(direction, **props):
    if type(direction) is not list or len(direction) != 3 or (not all((type(k) in (int, float) and -1 <= k <= 1 for k in direction))) or (direction[1] != 0) or (not math.isclose(math.hypot(*direction), 1.0, abs_tol=1e-06)):
        raise ValueError('需要水平单位向量 [X, 0, Z]')
    part = launcher._component(**props, editorMirror=True)
    vector = _msg(4, *(_float(i, v) for i, v in enumerate(direction, 1) if v))
    return _edit(part, [25, 1, 13, 4], vector)


def _read_float(field):
    if field.wire_type != g.WIRE_32BIT:
        raise ValueError('不是 float32')
    return struct.unpack('<f', struct.pack('<I', field.value))[0]


def _child(field, *path):
    for n in path:
        field = _at(field.children(), n)
    return field


def inspect_follower(entity):
    result = {}
    for kind in (9, 15):
        try:
            index, = components.wrapper_indices(entity.fields, 7, kind)
            field = entity.fields[index]
            if kind == 9:
                tracking = _child(field, 19, 7)
                if tracking == _msg(7, _int(1, 2), _msg(13)):
                    result['nativeFollower'] = dict(status='emptyTrackingBranch', supported=False, runtimeVerified=False, trackingType=2, trackingBranch=13, delay=None, warning='追踪分支 13 为空，没有延时参数。请重新检查跟随组件。')
                    continue
                delay = _read_float(_child(tracking, 12, 1))
                if field == _follow(delay):
                    result['nativeFollower'] = dict(status='invalidTrackingPair', supported=False, runtimeVerified=False, trackingType=2, trackingBranch=12, delay=delay, targetNode=668, space=1201, followType=1101, warning='类型 2 与延时分支 12 不匹配，回存会丢失延时。此处的 delay 仅为写入值。')
                continue
            sphere, settings = (_child(field, 25, 1, 2, 12), _child(field, 25, 1, 13))
            vec = {f.number: _read_float(f) for f in _child(settings, 4).children()}
            props = dict(direction=[vec.get(i, 0.0) for i in (1, 2, 3)], speed=_read_float(_child(settings, 2)), hold=_read_float(_child(settings, 5)), decay=_read_float(_child(settings, 6)), radius=_read_float(_child(sphere, 2)), centerY=_read_float(_child(sphere, 1, 2)))
            check = {k: 0.8 if k in ('hold', 'decay') and v == 0.800000011920929 else v for k, v in props.items()}
            if _current(**check) == field:
                result['currentJet'] = dict(slot=1, runtimeVerified=False, **props)
        except (ValueError, TypeError, OverflowError, struct.error):
            continue
    return result


def apply(data, op):
    key = op.get('op')
    if key not in OPS or set(op) != {'op', *OPS[key]['required']}:
        raise ValueError('跟随运动器或定向加速参数不完整')
    root = g.parse_fields(g.decode_container(data).payload)
    if g._all(root, 42) or not re.fullmatch(b'CNRELWin7\\.2\\.[0-9]+', _child(_at(root, 29), 1).data):
        raise ValueError('仅支持 7.2 超限关卡')
    before = geometry.read_entity_records_blob(data)
    records = {r.entity_id: r for r in before}
    if len(records) != len(before):
        raise ValueError('重复实体编号')
    obj = world._object(records, op['entityId'])
    if world._static_flag(obj):
        raise ValueError('需要干净的动态物件')
    kind = 15
    if components.wrapper_indices(obj.fields, 7, kind):
        raise ValueError('已有同类组件')
    props = {k: v for k, v in op.items() if k not in ('op', 'entityId')}
    part = _current(**props)
    changed, receipt = components._append_wrapper(data, obj.entity_id, 7, kind, part)
    expected = obj.fields.copy()
    expected.insert(components.group_indices(expected, 7)[-1] + 1, part)
    after = geometry.read_entity_records_blob(changed)
    if [r.entity_id for r in after] != list(records) or any((r.fields != (expected if r.entity_id == obj.entity_id else records[r.entity_id].fields) for r in after)):
        raise ValueError('回读发现其他实体被修改')
    info = inspect_follower(next((r for r in after if r.entity_id == obj.entity_id)))
    if ('nativeFollower' if kind == 9 else 'currentJet') not in info:
        raise ValueError('组件自检失败')
    return (changed, dict(entityId=obj.entity_id, bytesAddedToEntity=receipt['bodyGrowthBytes'], runtimeVerified=False, **info))
