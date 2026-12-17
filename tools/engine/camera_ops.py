from __future__ import annotations
from dataclasses import replace
import math
import struct
import gil_container as g
FLOATS = {'distance': 2, 'fov': 3, 'minDistance': 5, 'maxDistance': 6, 'minYaw': 15, 'maxYaw': 16, 'minPitch': 17, 'maxPitch': 18}
FIXED_FLOATS = {key: num for key, num in FLOATS.items() if num not in (15, 16)}
FIXED_MODE = 2
OPS = {'camera.clone': {'description': '从超限关卡内已有的 3D 镜头模板 sourceId 复制一个新模板。id 和 name 必须分别唯一。默认沿用可调水平角范围。指定 '
                                 'fixedYaw 会在副本上改为 2.5D 固定水平角，单位度，范围 [-180,180]，不能同时指定 '
                                 'minYaw/maxYaw。此模式需实机验证。仅追加镜头记录，保留默认镜头，运行时使用 261 按名称切换。',
                  'required': ['sourceId', 'id', 'name'],
                  'optional': ['distance',
                               'fov',
                               'minDistance',
                               'maxDistance',
                               'minYaw',
                               'maxYaw',
                               'minPitch',
                               'maxPitch',
                               'fixedYaw']},
 'camera.update': {'description': '修改关卡内已有的镜头模板。先 inspect 查询 cameras。distance 为默认视距，须在 minDistance 和 '
                                  'maxDistance 内。fov 为视场角，minYaw/maxYaw 为水平角范围，minPitch/maxPitch '
                                  '为俯仰角范围，单位为度。已有 2.5D 模板可用 fixedYaw 设置固定水平角，不能指定 '
                                  'minYaw/maxYaw。保留模式、偏移及未知字段。仅处理已识别的模板形状，渲染表现未验证。',
                   'required': ['id'],
                   'optional': ['name',
                                'distance',
                                'fov',
                                'minDistance',
                                'maxDistance',
                                'minYaw',
                                'maxYaw',
                                'minPitch',
                                'maxPitch',
                                'fixedYaw']}}


def _one(fields, number, wire=g.WIRE_LENGTH):
    found = g._all(fields, number)
    if len(found) != 1 or found[0].wire_type != wire:
        raise ValueError(f'镜头字段 {number} 缺失、重复或类型未识别')
    return found[0]


def _table(data):
    container = g.decode_container(data)
    root = g.parse_fields(container.payload)
    if not g._all(root, 18):
        return (container, root, [], {})
    records = _one(root, 18).children()
    cameras = {}
    for row in g._all(records, 1):
        pair = row.children()
        ident = _one(pair, 1, g.WIRE_VARINT).value
        if ident in cameras or not ident:
            raise ValueError('重复或无效的镜头 ID')
        cameras[ident] = pair
    return (container, root, records, cameras)


def _float(field):
    value = struct.unpack('<f', struct.pack('<I', field.value))[0]
    if not math.isfinite(value):
        raise ValueError('镜头参数必须为有限数字')
    return value


def _read(pair):
    fields = _one(pair, 2).children()
    name = _one(fields, 1).data.decode('utf-8')
    mode = _one(fields, 12, g.WIRE_VARINT).value if g._all(fields, 12) else None
    fixed = mode == FIXED_MODE
    if fixed and any((g._all(fields, number) for number in (15, 16))):
        raise ValueError('2.5D 镜头不能同时保存水平角范围')
    if not fixed and g._all(fields, 20):
        raise ValueError('未识别的镜头水平角配置')
    result = {'name': name}
    for key, num in (FIXED_FLOATS if fixed else FLOATS).items():
        result[key] = 0.0 if key == 'fixedYaw' and (not g._all(fields, num)) else _float(_one(fields, num, g.WIRE_32BIT))
    return result


def inspect(data):
    rows = []
    for ident, pair in _table(data)[3].items():
        try:
            rows.append({'id': ident, **_read(pair)})
        except ValueError:
            rows.append({'id': ident, 'unsupportedShape': True})
    return rows


def _patch(fields, number, children):
    original = _one(fields, number)
    out = list(fields)
    out[out.index(original)] = replace(original, data=g.encode_fields(children))
    return out


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    ident = op.get('id')
    cloning = op.get('op') == 'camera.clone'
    if type(ident) is not int or op.get('op') not in OPS:
        raise ValueError('请指定镜头操作和整数镜头 id')
    source = op.get('sourceId') if cloning else ident
    keys = op.keys() - ({'op', 'id', 'sourceId'} if cloning else {'op', 'id'})
    if not keys or keys - {'name', *FLOATS, 'fixedYaw'}:
        raise ValueError('请提供已知镜头参数，参见 describe camera.update')
    container, root, records, cameras = _table(data)
    if type(source) is not int or source not in cameras:
        raise ValueError(f'镜头 {source} 不存在')
    if cloning:
        if g._all(root, 42):
            raise ValueError('仅在超限关卡复制镜头')
        if not 1073741825 <= ident <= 1077936127 or ident in cameras:
            raise ValueError('镜头 id 越界或与本关镜头重复')
        if 'name' not in keys or any((op['name'] == _read(p)['name'] for p in cameras.values())):
            raise ValueError('新镜头需要唯一名称')
    pair = cameras[source]
    expected = _read(pair)
    fields = _one(pair, 2).children()
    if 'fixedYaw' in keys and 'fixedYaw' not in expected:
        if not cloning or g._all(fields, 12) or g._all(fields, 13):
            raise ValueError('只可从无显式模式及旋转跟随的超限默认镜头复制 2.5D 模板')
        fields = [f for f in fields if f.number not in (15, 16)]
        fields.append(g.Field(12, g.WIRE_VARINT, value=FIXED_MODE))
        expected.pop('minYaw')
        expected.pop('maxYaw')
        expected['fixedYaw'] = 0.0
    fixed = 'fixedYaw' in expected
    if fixed and keys & {'minYaw', 'maxYaw'}:
        raise ValueError('固定水平角与水平角范围不能混用')
    if fixed and 'fixedYaw' in keys and (not g._all(fields, 20)):
        fields.append(g.Field(20, g.WIRE_32BIT, value=0))
    if fixed:
        fields.sort(key=lambda f: f.number)
    floats = FIXED_FLOATS if fixed else FLOATS
    for key in keys:
        value = op[key]
        if key == 'name':
            if not isinstance(value, str) or not value.strip() or '\x00' in value:
                raise ValueError('镜头名称不可为空或含 NUL')
            field = _one(fields, 1)
            fields[fields.index(field)] = replace(field, data=value.encode('utf-8'))
            expected[key] = value
        else:
            if type(value) not in (int, float) or not abs(value) <= 3.4028234663852886e+38:
                raise ValueError(f'{key} 必须是有限 float32 数字')
            bits = struct.unpack('<I', struct.pack('<f', value))[0]
            field = _one(fields, floats[key], g.WIRE_32BIT)
            updated = replace(field, value=bits)
            fields[fields.index(field)] = updated
            expected[key] = _float(updated)
    if not 0 < expected['fov'] < 180:
        raise ValueError('要求 0 < fov < 180')
    if not 0 <= expected['minDistance'] <= expected['distance'] <= expected['maxDistance']:
        raise ValueError('要求 0 ≤ minDistance ≤ distance ≤ maxDistance')
    for axis, limit in (('Yaw', 180), ('Pitch', 89)):
        if axis == 'Yaw' and fixed:
            if not -limit <= expected['fixedYaw'] <= limit:
                raise ValueError('要求 -180 ≤ fixedYaw ≤ 180')
            continue
        if not -limit <= expected['min' + axis] <= expected['max' + axis] <= limit:
            raise ValueError(f'要求 -{limit} ≤ min{axis} ≤ max{axis} ≤ {limit}')
    index = next((i for i, r in enumerate(records) if r.number == 1 and r.children() == pair))
    updated_pair = _patch(pair, 2, fields)
    if cloning:
        old_id = _one(updated_pair, 1, g.WIRE_VARINT)
        updated_pair[updated_pair.index(old_id)] = replace(old_id, value=ident)
        records.append(replace(records[index], data=g.encode_fields(updated_pair)))
    else:
        records[index] = replace(records[index], data=g.encode_fields(updated_pair))
    payload = g.encode_fields(_patch(root, 18, records))
    result = g.encode_container(replace(container, payload=payload))
    final = _table(result)[3]
    if cloning and {i: p for i, p in final.items() if i != ident} != cameras:
        raise ValueError('复制操作意外修改原有镜头记录')
    after = _read(final[ident])
    if after != expected:
        raise ValueError('镜头参数读回不一致')
    return (result, {'id': ident, **after})
