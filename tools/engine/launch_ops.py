from __future__ import annotations
import math
import struct
import world_ops as world
import entity_component_copy as copy
import entity_geometry as eg
import gil_container as g
ACTION = 'entity.attachLauncher'
OPS = {'entity.attachLauncher': {'description': '给干净的超限动态物件添加球形触发区和朝上的角色弹射器。用节点 302 指定序号 '
                                          '1。旧配置重存丢失速率和方向，editorMirror 同写编辑字段，仍需实测。',
                           'required': ['entityId', 'speed', 'hold', 'decay', 'radius', 'centerY'],
                           'optional': ['editorMirror']}}


def _int(n, value):
    return g.Field(n, g.WIRE_VARINT, value=value)


def _float(n, value):
    return g.Field(n, g.WIRE_32BIT, value=struct.unpack('<I', struct.pack('<f', value))[0])


def _msg(n, *items):
    return g.Field(n, g.WIRE_LENGTH, data=g.encode_fields(items))


def _text(n, value):
    return g.Field(n, g.WIRE_LENGTH, data=value.encode('utf8'))


def _component(*, speed, hold, decay, radius, centerY, editorMirror=False):
    for k, v, a, b in (('speed', speed, 1, 16), ('hold', hold, 0.05, 0.8), ('decay', decay, 0.05, 0.8), ('radius', radius, 0.25, 3), ('centerY', centerY, 0.1, 2)):
        if type(v) not in (int, float) or not a <= v <= b or (not math.isfinite(v)):
            raise ValueError(f'垂直弹射器实验参数 {k} 仅支持 {a}–{b}')
    if type(editorMirror) is not bool:
        raise ValueError('editorMirror 需要布尔值')
    sphere = _msg(12, _msg(1, _float(2, centerY)), _float(2, radius))
    area = _msg(2, _int(1, 1), sphere, _text(502, '踏面'), _int(503, 1))
    mirror = [_float(501, speed), _int(507, 1811)] if editorMirror else []
    extra = [_msg(5)] if editorMirror else []
    launch = _msg(13, _int(1, 1811), _float(2, speed), _msg(4, _float(2, 1.0)), _float(5, hold), _float(6, decay), *mirror)
    device = _msg(1, _int(1, 1), area, _int(3, 1802), *extra, launch, _int(502, 1), _int(503, 1), _text(504, '踏空'), _int(505, 1))
    return _msg(7, _int(1, 15), _int(2, 1), _msg(25, device, _int(2, 1)))


def inspect_launcher(entity):

    def child(message, n):
        field, = g._all(message.children(), n)
        return field

    def number(message, n):
        f = child(message, n)
        if f.wire_type != g.WIRE_32BIT:
            raise ValueError('弹射器参数不是 float32')
        return struct.unpack('<f', struct.pack('<I', f.value))[0]
    indices = copy.wrapper_indices(entity.fields, 7, 15)
    if len(indices) != 1:
        return {}
    field = entity.fields[indices[0]]
    try:
        device = child(child(field, 25), 1)
        sphere = child(child(device, 2), 12)
        launch = child(device, 13)
        args = dict(speed=number(launch, 2), hold=number(launch, 5), decay=number(launch, 6), radius=number(sphere, 2), centerY=number(child(sphere, 1), 2))
        check = {k: 0.8 if k in ('hold', 'decay') and v == 0.800000011920929 else v for k, v in args.items()}
        if g._all(launch.children(), 501):
            check['editorMirror'] = args['editorMirror'] = True
        if _component(**check) != field:
            return {}
    except (ValueError, TypeError, struct.error, OverflowError):
        return {}
    return {'verticalLauncher': dict(slot=1, trigger='sphere', direction=[0, 1, 0], runtimeVerified=False, **args)}


def apply(data, op):
    required = {'op', *OPS[ACTION]['required']}
    if op.get('op') != ACTION or not required <= set(op) <= required.union(OPS[ACTION]['optional']):
        raise ValueError('请使用 entity.attachLauncher 所列参数')
    roots = g.parse_fields(g.decode_container(data).payload)
    if g._all(roots, 42):
        raise ValueError('垂直弹射器仅支持超限关卡')
    before = eg.read_entity_records_blob(data)
    records = {e.entity_id: e for e in before}
    if len(records) != len(before):
        raise ValueError('重复的实体编号')
    obj = world._object(records, op['entityId'])
    if copy.wrapper_indices(obj.fields, 7, 15):
        raise ValueError('已有角色扰动装置，拒绝覆盖')
    if world._static_flag(obj):
        raise ValueError('需要原始动态物件')
    part = _component(**{k: v for k, v in op.items() if k not in {'op', 'entityId'}})
    changed, info = copy._append_wrapper(data, obj.entity_id, 7, 15, part)
    expected = obj.fields.copy()
    expected.insert(copy.group_indices(expected, 7)[-1] + 1, part)
    after = eg.read_entity_records_blob(changed)
    if [e.entity_id for e in after] != list(records) or any((e.fields != (expected if e.entity_id == obj.entity_id else records[e.entity_id].fields) for e in after)):
        raise ValueError('写入角色扰动装置影响了其余实体')
    read = inspect_launcher(next((e for e in after if e.entity_id == obj.entity_id)))
    if not read:
        raise ValueError('角色扰动装置读回不一致')
    return (changed, dict(entityId=obj.entity_id, runtimeVerified=False, bytesAddedToEntity=info['bodyGrowthBytes'], **read))
