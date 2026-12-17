from __future__ import annotations
import math
from world_codec import need


def valid(kind, val):
    if kind == '整数':
        return type(val) is int and -2147483648 <= val <= 2147483647
    if kind == '布尔值':
        return type(val) is bool
    if kind == '浮点数':
        return type(val) in (float, int) and math.isfinite(val) and (abs(val) <= 3.40282345e+38)
    if kind == '三维向量':
        return type(val) is list and len(val) == 3 and all((valid('浮点数', v) for v in val))
    if kind == '字符串':
        return type(val) is str and '\x00' not in val
    if kind in ('GUID', '阵营', '元件ID', '配置ID'):
        return type(val) is int and 0 <= val <= 4294967295
    return False


def schema_fields(fields, notice):
    names = set()
    for f in fields:
        need(f['name'] not in names, '字段名重复')
        names.add(f['name'])
        is_list = f['type'].endswith('列表')
        if not notice:
            need(is_list == ('maxLength' in f), '存档列表须给定 maxLength，标量不能指定上限')
        else:
            need('maxLength' not in f, '通知支持列表，其大小按编辑器数据量计算')
    return names


def records(key, a):
    notice = key == 'notice'
    fields = a['fields']
    previous = a.get('previous', [])
    names = schema_fields(fields, notice)
    schema_fields(previous, notice)
    need(len(fields) >= len(previous), '已发布字段不能减少')
    for x, y in zip(previous, fields):
        need(x['name'] == y['name'] and x['type'] == y['type'], '升级不得改变原字段名称、类型或位置')
        need(y.get('maxLength', 0) >= x.get('maxLength', 0), '升级后字段列表不能缩短')
    limit = a['limit']
    need(limit >= a.get('previousLimit', 0), '升级后列表容量不能缩小')
    if notice and 'units' in a:
        need(len(a['units']) == len(a['rows']), '每条通知都需有对应的编辑器数据量')
    rows = []
    overflow = []
    for i, row in enumerate(a['rows']):
        need(set(row) == names, f'记录 {i + 1} 包含缺少或多余的字段')
        out = {}
        for field in fields:
            name, kind = (field['name'], field['type'])
            value = row[name]
            if kind.endswith('列表'):
                need(type(value) is list and all((valid(kind[:-2], x) for x in value)), f'记录 {i + 1} 的 {name} 列表类型不符')
                n = field.get('maxLength', len(value))
                if len(value) > n:
                    overflow.append({'row': i + 1, 'field': name, 'dropped': len(value) - n})
                out[name] = value[:n]
            else:
                need(valid(kind, value), f'记录 {i + 1} 的 {name} 类型不符')
                out[name] = value
        rows.append(out)
    packet = {'schema': 'qx.world.' + key + '.v1', 'name': a['name'], 'fields': fields, 'limit': limit}
    kept = rows[:limit]
    if len(rows) > limit:
        overflow.append({'rowsDropped': len(rows) - limit})
    if key == 'mirror':
        packet.update(variable='2_mirror_1', primary={'index': 1, 'type': '整数', 'value': a['key']}, rows=kept)
    elif notice:
        packet.update(received=kept if a['receive'] else [], queue=[] if a['receive'] else kept, units=a.get('units'), unitsVerified=False)
    else:
        packet.update(rows=kept)
    return {'packet': packet, 'losses': overflow, 'lossless': not overflow, 'needsEditorBudget': True, 'dataScope': 'local-only', 'networkCalled': False}
