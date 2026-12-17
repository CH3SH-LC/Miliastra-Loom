from __future__ import annotations
from contracts import load, pairs
import functools
import hashlib
import math
from dataclasses import replace
import entity_create_from_template as donor
import entity_edit as ee
import entity_geometry as eg
import entity_transform_rs as vectors
import gil_container as g
import template_component_sets as signatures
import terrain
import terrain_create as creator
import terrain_model as model
import terrain_shapes_v3 as shapes
import terrain_transform as translation
import variable_ops
OPS = {'terrain.paint': {'description': '修改已有格。terrain 是从 0 起的地形序号。rect 为闭区间 [x1,z1,x2,z2]。可填 height '
                                  '层数、material 本地材质 ID、path 布尔值、slope 对象 '
                                  "{type:1..3,direction:'x+'|'x-'|'z+'|'z-'} 或 null 清除。水体单独用 waterType，1 "
                                  '将顶层变成水，0 恢复地面。也可用 cells 数组逐格传 x、z 和上述属性。每批最多 4096 格。',
                   'required': [],
                   'optional': ['terrain',
                                'rect',
                                'cells',
                                'height',
                                'material',
                                'path',
                                'slope',
                                'waterType']},
 'terrain.generate': {'description': '在当前地形空白处批量新建格。必须给 height，material 默认 0。rect 为网格闭区间，可改用 cells 逐格给 '
                                     'x、z、height 和可选材质、路径或坡度。',
                      'required': [],
                      'optional': ['terrain', 'rect', 'cells', 'height', 'material', 'path', 'slope']},
 'terrain.erase': {'description': '按 rect 或 cells 删除已有地块。拒绝清空整片地形。',
                   'required': [],
                   'optional': ['terrain', 'rect', 'cells']},
 'terrain.create': {'description': '追加默认 20×20 地形。id 必须空闲，delta 为相对首块原点的世界平移，单位米。',
                    'required': ['id', 'name', 'delta'],
                    'optional': []},
 'terrain.translate': {'description': '平移指定地形。terrain 是从 0 起的序号，delta 为世界坐标 [x,y,z] 米。',
                       'required': ['delta'],
                       'optional': ['terrain']},
 'entity.place': {'description': '按 template '
                                 '放置物件，继承样本的组件和参数。只能使用本关的物件。同模板的组件结构、挂载图或行为不一致时须指定 '
                                 'prototype。无样本时可显式指定 prototype 为本关物件 '
                                 'ID，沿用其组件，仅替换模型引用，需自行核实资源编号。registerInSourceTab 为 true '
                                 '时将整批新物件追加到本关源物件的唯一物件页签。默认不改页签。dynamic 为 true '
                                 '时使用原型对应的默认动态组件，原物件不变。缺少已验证的样本时拒绝。id 是新实体起始 ID。position 为世界坐标。可指定 '
                                 'name、rotation 三轴度数、scale 正数或三轴比例（至多 50），repeat 和 step 生成等距阵列。也可用 '
                                 'positions 坐标数组。',
                  'required': ['id', 'template'],
                  'optional': ['position',
                               'rotation',
                               'scale',
                               'name',
                               'positions',
                               'repeat',
                               'step',
                               'prototype',
                               'registerInSourceTab',
                               'dynamic']},
 'entity.copy': {'description': '复制本关物件。source 是原物件 ID，id 是新起始 ID。位置、旋转、缩放、阵列同 entity.place。',
                 'required': ['id', 'source'],
                 'optional': ['position', 'rotation', 'scale', 'name', 'positions', 'repeat', 'step']},
 'entity.transform': {'description': '按 id 改物件的 position、rotation（三轴度数）、scale（正数或三轴比例）或 name。',
                      'required': ['id'],
                      'optional': ['position', 'rotation', 'scale', 'name']},
 'entity.delete': {'description': '移除指定物件，若仍有 ID 引用则拒绝，保留系统实体。', 'required': ['id'], 'optional': []},
 'entity.static': {'description': '将已知结构且未挂图的物件设为静态或动态。只允许默认行为组件，转动态优先使用同模板的本关动态样本。可用 source 指定 inspect '
                                  '中 dynamicSource 为 true 的同模板物件。',
                   'required': ['id', 'static'],
                   'optional': ['source']},
 'entity.variables': {'description': '在关卡实体或已有变量组件的动态物件上按名称批量声明变量。支持 '
                                     'int（0..2147483647）、bool、float（至多四位小数）、string、intList、boolList、floatList、stringList '
                                     '和 configId（正整数，仅编码，不检查资源）。update 为 true '
                                     '时只改同名同型变量的初值。节点图须使用同一实体及变量名。',
                      'required': ['id', 'variables'],
                      'optional': ['update']}}


def _keys(obj, allowed):
    if type(obj) is not dict or set(obj) - set(allowed):
        raise ValueError(f'参数必须为对象且只能使用 {sorted(allowed)}')


def _int(value, label, lo=1, hi=4294967295):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f'{label} 必须是 {lo}..{hi} 的整数')
    return value


def _vec(value, label):
    if type(value) is not list or len(value) != 3:
        raise ValueError(f'{label} 必须为 [x,y,z]')
    try:
        if any((type(x) not in (int, float) or not math.isfinite(x) for x in value)):
            raise ValueError(f'{label} 仅支持有限数值')
        result = tuple((translation.float32(x) for x in value))
        if not all(map(math.isfinite, result)):
            raise OverflowError
        return result
    except OverflowError:
        raise ValueError(f'{label} 超出 float32 范围') from None


def _name(value):
    if type(value) is not str or not value.strip() or '\x00' in value:
        raise ValueError('name 必须是非空字符串且不能包含空字符')
    return value


def _message(number, children):
    return g.Field(number, g.WIRE_LENGTH, data=g.encode_fields(children))


def _replace_terrain(blob, index, parts):
    container, roots, at = translation.container_roots(blob)
    _, children, target = translation.entry_parts(roots, at, index)
    children[target] = _message(1, parts)
    roots[at] = _message(7, children)
    return g.encode_container(replace(container, payload=g.encode_fields(roots)))


def _translate(blob, index, delta):
    entries = creator.terrain_entries(blob)
    if index >= len(entries):
        raise ValueError('terrain 序号不存在')
    parts, at = translation.split_entry(entries[index])
    old, _ = translation.decode_xyz(parts[at])
    xyz = _vec([a + b for a, b in zip(old, delta)], '地形平移结果')
    if xyz == old:
        raise ValueError('平移不会改变地形坐标')
    holder = next((x for x in parts[at].children() if x.number == 1))
    if sorted((x.number for x in holder.children())) != [1, 2, 3]:
        raise ValueError('无法无损平移未知格式的地形')
    parts[at] = translation.rebuild_transform(parts[at], xyz)
    after = _replace_terrain(blob, index, parts)
    check = creator.terrain_entries(after)
    decoded = terrain._decode_terrain(check[index])
    if decoded.transform != xyz or any((f.data != other.data for j, (f, other) in enumerate(zip(entries, check)) if j != index)):
        raise ValueError('地形平移读回不符')
    prev, cells = translation.entry_signature(entries[index])
    curr, cells_after = translation.entry_signature(check[index])
    if cells != cells_after or {k for k in prev if prev[k] != curr.get(k)} != {3}:
        raise ValueError('平移改变了非坐标字段')
    return (after, {'terrain': index, 'terrainId': decoded.terrain_id, 'position': list(xyz), 'cells': len(decoded.cells)})
_PAINT = {'height', 'material', 'path', 'slope', 'waterType'}


def _cells(op, action):
    keys = set() if action == 'erase' else _PAINT
    common = {'op', 'terrain'}
    if 'cells' in op:
        _keys(op, common | {'cells'})
        cells = op['cells']
        if type(cells) is not list or not 1 <= len(cells) <= model.MAX_EDITS:
            raise ValueError('cells 必须为 1..4096 个明确坐标的属性对象')
        for cell in cells:
            _keys(cell, keys | {'x', 'z'})
        return cells
    _keys(op, keys | common | {'rect'})
    rect = op.get('rect')
    if type(rect) is not list or len(rect) != 4:
        raise ValueError('必须指定 rect=[x1,z1,x2,z2] 或 cells')
    x1, z1, x2, z2 = [_int(x, 'rect', 0, model.LIMIT - 1) for x in rect]
    if x2 < x1 or z2 < z1 or (x2 - x1 + 1) * (z2 - z1 + 1) > model.MAX_EDITS:
        raise ValueError('rect 需要递增的含边界坐标，每批最多 4096 格')
    values = {k: op[k] for k in keys if k in op}
    return [dict(values, x=x, z=z) for z in range(z1, z2 + 1) for x in range(x1, x2 + 1)]


def _brush(rows, cells, action):
    current = {r[0]: r for r in rows}
    material_ids = {0} | {r[2] for r in rows}
    water_pairs = {(0, 1)} | {(r[2], r[3]) for r in rows if r[3]}
    seen, updates = (set(), {})
    for cell in cells:
        k = model.key(cell.get('x'), cell.get('z'))
        if k in seen:
            raise ValueError(f'重复地块坐标 {k & 65535},{k >> 16}')
        seen.add(k)
        before = current.get(k)
        if (before is None) != (action == 'generate'):
            raise ValueError(f'坐标 [{k & 65535},{k >> 16}] 与 {action} 不匹配，已有格用 paint/erase，空格用 generate')
        if action == 'erase':
            updates[k] = None
            continue
        if 'waterType' in cell:
            if action != 'paint' or set(cell) != {'waterType', 'x', 'z'}:
                raise ValueError('waterType 需单独对已有格使用')
            water = _int(cell['waterType'], 'waterType', 0)
            if water == before[3]:
                continue
            if before[4] or before[5]:
                raise ValueError('水体与路径/斜坡冲突，需先明确清除路径或斜坡')
            if water and (before[2], water) not in water_pairs:
                raise ValueError('没有此材质和水体组合的真实样本')
            after = before.copy()
            after[1] += int(bool(before[3])) - int(bool(water))
            after[3] = water
            model.uint(after[1], 'water height', model.LIMIT - 1)
        else:
            edit = dict(cell)
            if action == 'generate':
                edit.setdefault('material', 0)
                _int(edit.get('height'), 'height', 1, model.LIMIT - 1)
            if not _PAINT.intersection(edit):
                raise ValueError('缺少地形笔刷属性')
            if 'material' in edit and _int(edit['material'], 'material', 0) not in material_ids:
                raise ValueError('未知材质，仅支持当前地形已有材质及默认材质 0')
            if 'height' in edit:
                _int(edit['height'], 'height', 0, model.LIMIT - 1)
            if before and before[3] and ((edit.get('material', before[2]), before[3]) not in water_pairs):
                raise ValueError('新材质与水体的组合未经样本确认')
            if 'path' in edit or 'slope' in edit:
                edit['op'] = 'surface'
                try:
                    after = shapes.apply(before, k, edit, material_ids)
                except ValueError as exc:
                    if str(exc) == 'NO_OP_CELL_EDIT':
                        continue
                    raise
            else:
                after = before.copy() if before else [k, 0, 0, 0, 0, 0]
                after[1] = edit.get('height', after[1])
                after[2] = edit.get('material', after[2])
                if not after[1] and (after[4] or after[5]):
                    raise ValueError('带路径或斜坡的地块须保留正高度，删除地块请用 terrain.erase')
                if not model.present(after):
                    raise ValueError('空格请用 terrain.erase 删除')
        if before != after:
            updates[k] = after
    if not updates:
        raise ValueError('NO_OP_CELL_EDIT：所选格已是目标状态')
    return updates


def _edit_cells(data, op, index, action):
    decoded = model.decode_save(data)
    if index >= len(decoded['terrains']):
        raise ValueError('terrain 序号不存在')
    target = decoded['terrains'][index]
    if target['unknownCellFields']:
        raise ValueError('地形含未识别的格字段，无法安全更改')
    cells = _cells(op, action)
    updates = _brush(target['cells'], cells, action)
    expected = {r[0]: r for r in target['cells']}
    expected.update(updates)
    expected = sorted((r for r in expected.values() if r))
    if not 1 <= len(expected) <= model.MAX_CELLS:
        raise ValueError('地形不可为空或超出地块容量')

    def encoded(row):
        return _message(4, [g.Field(i, g.WIRE_VARINT, value=n) for i, n in enumerate(row, 1) if n or i == 1])
    parts = creator.entry_parts(creator.terrain_entries(data)[index])
    if action == 'generate':
        parts.extend((encoded(updates[k]) for k in sorted(updates)))
    else:
        new = []
        for part in parts:
            k = creator.cell_coord(part) if part.number == 4 else None
            if k not in updates:
                new.append(part)
            elif updates[k]:
                new.append(encoded(updates[k]))
        parts = new
    result = _replace_terrain(data, index, parts)
    check = model.verify_expected_save(data, result, target['terrainId'], expected, set(updates))
    if not check['ok'] or check['changedTopLevelFields']:
        raise ValueError(f"地形读回不符 {check['failures']}")
    return (result, {'terrain': index, 'terrainId': target['terrainId'], 'cells': check['cellCount'], 'selected': len(cells), 'changed': len(updates), 'sample': [{'x': k & 65535, 'z': k >> 16, 'columns': dict(zip(terrain.CELL_COLUMNS.values(), row)) if row else None} for k, row in list(updates.items())[:3]]})
_STATIC = tuple(((group, kind) for group, kinds in ((5, (1, 13, 14, 19, 38, 40, 52, 61, 62, 111)), (6, (1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 16, 17, 19, 20, 22))) for kind in kinds))
_DYNAMIC = _STATIC + tuple(((7, k) for k in (1, 3, 6, 14, 18, 19)))
_DEFAULT_BEHAVIOUR = {'59a56a438f9153f100bc302491f62ddca7b9c703a76ddca57c581bf1e393b675', '223e8a539c1ce9192f851d720f6f716dbad73214bf79c8944c8e87e5b4bffb53'}


@functools.lru_cache(maxsize=1)
def _prefabs():
    return range(20000000, 21000000)


def _is_object(r):
    return r.tag in _prefabs() and r.ref == {1: r.tag, 2: 1} and (r.transform is not None) and all((sum((f.number == n for f in r.fields)) == 1 for n in (1, 2, 8)))


def _static_state(r):
    if any((c.kind is None for c in r.components)) or r.signature not in (_STATIC, _DYNAMIC):
        raise ValueError('动静转换仅支持已确认的 25 或 31 组件物件')
    identity = r.component(5, 1).payload
    if identity is None or identity.number != 11:
        raise ValueError('缺少物件基础信息')
    flags = [f for f in identity.children() if f.number == 2]
    if r.signature == _STATIC and len(flags) == 1 and (flags[0].value == 1) and (flags[0].wire_type == 0):
        return True
    if r.signature == _DYNAMIC and (not flags):
        return False
    raise ValueError('未知的静态标志，拒绝覆盖')


def _static_flag(r):
    static = _static_state(r)
    graph = r.component(6, 3).raw
    if len(graph) != 2 or graph[1] != g.Field(13, g.WIRE_LENGTH, data=b''):
        raise ValueError('不能转换已挂图或含未知节点数据的物件')
    if not static:
        group = g.encode_fields([f for f in r.fields if f.number == 7])
        if hashlib.sha256(group).hexdigest() not in _DEFAULT_BEHAVIOUR:
            raise ValueError('未知的行为组件或已有自定义变量，拒绝覆盖')
    return static


def inspect_object(record):
    info = {'objectEditable': False, 'static': None, 'dynamicSource': False, 'hasVariableSlot': variable_ops.has_slot(record)}
    try:
        if _is_object(record):
            info['objectEditable'] = True
            info['static'] = _static_state(record)
            info['dynamicSource'] = not _static_flag(record)
    except ValueError:
        pass
    return info


def _placement_signature(record):
    behavior = tuple((g.encode_fields(c.raw) for c in record.components if c.group == 7 or (c.group == 6 and c.kind == 3)))
    return (signatures.signature_of(record), behavior)


def _local_templates(records):
    grouped = {}
    for record in records:
        if _is_object(record):
            grouped.setdefault(record.tag, []).append(record)
    return {tag: rows[0] if len({_placement_signature(r) for r in rows}) == 1 else None for tag, rows in grouped.items()}


def available_templates(data: bytes, local_only=False) -> list[int]:
    local = _local_templates(eg.read_entity_records_blob(data))
    ids = {k for k, v in local.items() if v is not None}
    return sorted(ids)


def _object(records, key):
    entity = records.get(_int(key, '实体 ID'))
    if entity is None or not _is_object(entity):
        raise ValueError(f'找不到可编辑的场景物件 {key}，禁止把系统实体当作物件')
    return entity


def _choose(records, op):
    if op['op'] == 'entity.copy':
        source = _object(records, op.get('source'))
        return (source, source.tag, {'origin': 'copy'})
    tag = _int(op.get('template'), 'template')
    if tag not in _prefabs():
        raise ValueError(f'模板 {tag} 不在物件目录')
    if 'prototype' in op:
        source = _object(records, op['prototype'])
        if source.tag == tag:
            return (source, tag, {'origin': 'explicit-local'})
        _static_flag(source)
        return (source, tag, {'origin': 'prototype-retarget', 'warning': '仅替换模型引用和名称。沿用原物件的组件和参数，未验证运行效果。'})
    local = _local_templates(records.values())
    if tag in local:
        if local[tag] is None:
            raise ValueError(f'本关模板 {tag} 的组件、挂载图或行为不一致，请用 prototype 明确指定源物件 ID')
        return (local[tag], tag, {'origin': 'local'})
    raise ValueError(f'没有模板 {tag} 的同型样本。可用 prototype 显式选择本关物件并继承其组件。')


def _retarget(body, tag):
    fields = g.parse_fields(body)
    for i, f in enumerate(fields):
        if f.number == 8:
            fields[i] = replace(f, value=tag)
        if f.number == 2:
            inner = f.children()
            if sorted(((c.number, c.wire_type) for c in inner)) != [(1, 0), (2, 0)]:
                raise ValueError('未知的模板引用格式')
            fields[i] = _message(2, [replace(c, value=tag) if c.number == 1 else c for c in inner])
    return g.encode_fields(fields)


def _prototype_behaviour():

    def number(key, value):
        return g.Field(key, g.WIRE_VARINT, value=value)

    def text(key, value):
        return g.Field(key, g.WIRE_LENGTH, data=value.encode('utf-8'))

    def fx(key, title):
        return _message(key, [number(3, 1), number(4, 1), _message(5, []), _message(6, []), g.Field(7, g.WIRE_32BIT, value=1065353216), _message(8, []), _message(10, []), number(11, 1), text(503, title), number(507, 13), number(508, 2)])

    def group(kind, content):
        return _message(7, [number(1, kind), number(2, 1), _message(kind + 10, content)])
    fields = [group(18, [fx(9, '受击特效'), fx(10, '被击倒特效'), text(11, 'GI_RootNode')])]
    fields.extend((group(kind, []) for kind in (1, 3, 19, 6, 14)))
    digest = hashlib.sha256(g.encode_fields(fields)).hexdigest()
    if digest not in _DEFAULT_BEHAVIOUR or digest != '59a56a438f9153f100bc302491f62ddca7b9c703a76ddca57c581bf1e393b675':
        raise ValueError('默认动态组件与已核对的布局不符')
    return fields


def _dynamic_source(records, tag, op, *, allow_defaults=False):
    if 'source' in op:
        return (_object(records, op['source']), {'origin': 'explicit-local'})
    local = {}
    for candidate in records.values():
        if candidate.tag != tag or not _is_object(candidate):
            continue
        try:
            if not _static_flag(candidate):
                group = g.encode_fields([f for f in candidate.fields if f.number == 7])
                local.setdefault(group, candidate)
        except ValueError:
            continue
    if len(local) > 1:
        raise ValueError('本关同模板有多种默认行为组件，请用 source 指定动态物件')
    if local:
        return (next(iter(local.values())), {'origin': 'local'})
    if allow_defaults and tag == 20001001:
        return (None, {'origin': 'beyond-7.2-defaults'})
    raise ValueError('缺少同模板的动态物件样本，需有 dynamicSource 为 true 的同模板物件')


def _switch(records, record, op, *, allow_defaults=False):
    _keys(op, {'op', 'id', 'static', 'source'})
    static = op.get('static')
    if type(static) is not bool or static == _static_flag(record):
        raise ValueError('static 必须是改变当前状态的布尔值')
    behavior, details = ([], {'static': static})
    if static:
        if 'source' in op:
            raise ValueError('转静态不使用 source')
    else:
        source, provenance = _dynamic_source(records, record.tag, op, allow_defaults=allow_defaults)
        details.update(provenance)
        if source is None:
            behavior = _prototype_behaviour()
        else:
            if source.tag != record.tag or _static_flag(source):
                raise ValueError('必须有同模板的动态物件样本，可通过 source 指定同关样本')
            behavior = [f for f in source.fields if f.number == 7]
            details.update(sourceId=source.entity_id)
    result = []
    for field in record.fields:
        if field.number == 7:
            continue
        if field.number == 8:
            result.extend(behavior)
        if field.number == 5:
            wrapper = field.children()
            if any((c.number == 1 and c.value == 1 for c in wrapper)):
                for i, c in enumerate(wrapper):
                    if c.number == 11:
                        payload = [x for x in c.children() if x.number != 2]
                        if static:
                            payload.append(g.Field(2, g.WIRE_VARINT, value=1))
                        wrapper[i] = _message(11, payload)
                field = _message(5, wrapper)
        result.append(field)
    return (g.encode_fields(result), details)


def _positions(op):
    if 'positions' in op:
        places = op['positions']
        if {'position', 'repeat', 'step'} & op.keys() or type(places) is not list or (not 1 <= len(places) <= 3000):
            raise ValueError('positions 需要 1..3000 个坐标，不可同时指定 position、repeat 或 step')
        return [_vec(v, 'positions') for v in places]
    origin = _vec(op.get('position'), 'position')
    count = _int(op.get('repeat', 1), 'repeat', 1, 3000)
    if count == 1:
        if 'step' in op:
            raise ValueError('step 只用于 repeat 大于 1 的阵列')
        return [origin]
    step = _vec(op.get('step'), 'step')
    if not any(step):
        raise ValueError('阵列间距不可为零')
    positions = [_vec([a + n * b for a, b in zip(origin, step)], 'position') for n in range(count)]
    if len(set(positions)) != count:
        raise ValueError('阵列间距过小，float32 坐标重叠，请增大 step')
    return positions


def _register_in_source_tab(data, source_id, ids):
    import system_ops as system
    group = 200
    before = system._tabs(data)
    member = system.directory.Member
    donor = member(group, source_id)
    tab = system._one((t for t in before if donor in t.members), '本关源物件所在页签')
    if tab.entry_id is None or tab.members.count(donor) != 1:
        raise ValueError('源物件页签无编号或物件重复')
    others = [m for m in tab.members if m.group != group]
    if others:
        import creature_ops
        actors = {item['id'] for item in creature_ops.inspect(data)}
        allowed = {member(400, ident) for ident in actors}
        if any((m not in allowed for m in others)):
            import library_ops
            for obj in library_ops.inspect(data):
                if not obj.get('unsupportedShape'):
                    allowed.update((member(100, obj['id']), member(400, obj['previewId'])))
        if tab.entry_id != 3 or len(others) != len(set((m.member_id for m in others))) or any((m not in allowed for m in others)):
            raise ValueError('源物件页签存在未核对的其他成员')
    taken = {m.member_id for t in before for m in t.members if m.group == group}
    if taken.intersection(ids):
        raise ValueError('新物件 ID 已登记在物件页签中')
    children = system._field(g.parse_fields(system._payload(data)), 6).children()
    body = system._field(tab.raw, 3).children()
    additions = [_message(5, [g.Field(1, g.WIRE_VARINT, value=group), g.Field(2, g.WIRE_VARINT, value=key)]) for key in ids]
    children[tab.index] = system._tab_body(tab, body + additions)
    result, after = system._tab_write(data, before, children)
    expected = tab.members + [member(group, key) for key in ids]
    if system._get_tab(after, tab.entry_id).members != expected or system._field(g.parse_fields(system._payload(result)), 6).children() != children:
        raise ValueError('物件页签成员读回不符')
    return (result, {'tabId': tab.entry_id, 'group': group, 'registeredCount': len(ids)})


def _entities(blob, op):
    action = op['op']
    eid = _int(op.get('id'), 'id')
    container = ee._level_payload(blob)
    roots = g.parse_fields(container.payload)
    if sum((f.number == 5 for f in roots)) != 1:
        raise ValueError('需要唯一的实体表')
    at = ee._table_field(roots)
    entries = roots[at].children()
    records = {r.entity_id: r for r in eg.read_entity_records_blob(blob)}
    if None in records or len(entries) != len(records):
        raise ValueError('实体 ID 重复或实体表格式不受支持')
    common = {'op', 'id'}
    properties = {'position', 'rotation', 'scale', 'name'}
    details, expected = ({}, {})
    adding = action in ('entity.place', 'entity.copy')
    if adding or action == 'entity.transform':
        if adding:
            selectors = {'source'} if action == 'entity.copy' else {'template', 'prototype', 'registerInSourceTab', 'dynamic'}
            _keys(op, common | properties | selectors | {'positions', 'repeat', 'step'})
            if type(op.get('registerInSourceTab', False)) is not bool:
                raise ValueError('registerInSourceTab 必须是布尔值')
            source, tag, details = _choose(records, op)
            if op.get('registerInSourceTab') and records.get(source.entity_id) is not source:
                raise ValueError('登记页签需要本关已登记的物件作为源物件')
            if type(op.get('dynamic', False)) is not bool:
                raise ValueError('dynamic 必须是布尔值')
            if op.get('dynamic') and _static_flag(source):
                versions = [r.data for r in roots if r.number == 43]
                allow_defaults = versions == [b'7.2.0'] and (not any((r.number == 42 for r in roots)))
                promoted, meta = _switch(records, source, {'static': False}, allow_defaults=allow_defaults)
                source = replace(source, fields=g.parse_fields(promoted))
                details['dynamicDonor'] = meta
            places = _positions(op)
            if sum((_is_object(r) for r in records.values())) + len(places) > 3000:
                raise ValueError('超过编辑时实体上限 3000')
            _int(eid, '物件起始 ID', 1077936129, 1082130431 - len(places) + 1)
            details.update(sourceId=source.entity_id, template=tag)
        else:
            _keys(op, common | properties)
            if not op.keys() & properties:
                raise ValueError('未指定要更改的物件属性')
            source = _object(records, eid)
            tag = source.tag
            places = [_vec(op['position'], 'position') if 'position' in op else None]
        name = _name(op['name']) if 'name' in op else f'物件 {tag}' if tag != source.tag else None
        rotation = _vec(op['rotation'], 'rotation') if 'rotation' in op else None
        scale = op.get('scale')
        if 'scale' in op:
            scale = _vec(scale if type(scale) is list else [scale] * 3, 'scale')
            if min(scale) <= 0 or max(scale) > 50:
                raise ValueError('scale 必须在 (0,50] 范围')
        for i, position in enumerate(places):
            key = eid + i
            if adding:
                if key in records or g.write_varint(key) in blob:
                    raise ValueError(f'新物件 ID {key} 已出现，请更换起始 id')
                body = donor.clone_record(source, key, position, name)
                if tag != source.tag:
                    body = _retarget(body, tag)
            else:
                body = entries[source.index].data
                if name is not None:
                    body = donor._rewrite_name(body, name)
                if position is not None:
                    body = vectors.rewrite_record(body, ee.POSITION_FIELD, position)
            if rotation is not None:
                body = vectors.rewrite_record(body, vectors.ROTATION_FIELD, rotation)
            if scale is not None:
                body = vectors.rewrite_record(body, vectors.SCALE_FIELD, scale)
            if adding:
                entries.append(g.Field(1, g.WIRE_LENGTH, data=body))
            else:
                entries[source.index] = replace(entries[source.index], data=body)
            expected[key] = (position, rotation, scale, name)
    else:
        source = _object(records, eid)
        tag = source.tag
        if action == 'entity.delete':
            _keys(op, common)
            del entries[source.index]
        else:
            body, details = _switch(records, source, op)
            entries[source.index] = replace(entries[source.index], data=body)
            expected[eid] = (None, None, None, None)
    roots[at] = _message(5, entries)
    data = g.encode_container(replace(container, payload=g.encode_fields(roots)))
    if op.get('registerInSourceTab'):
        data, registration = _register_in_source_tab(data, source.entity_id, list(expected))
        details.update(registration)
    check = {r.entity_id: r for r in eg.read_entity_records_blob(data)}
    if len(check) != len(entries):
        raise ValueError('实体记录数不符')
    if action == 'entity.delete':
        if eid in check or g.write_varint(eid) in data:
            raise ValueError('物件 ID 仍被引用，不能安全删除')
        return (data, {'removed': eid, 'count': len(check)})
    samples = []
    for key, (position, rotation, scale, name) in expected.items():
        row = _object(check, key)
        t = row.transform
        coords = (t.position.triple(), t.rotation.triple(), t.scale.triple())
        if row.tag != tag or any((want is not None and want != got for want, got in zip((position, rotation, scale), coords))) or (op.get('dynamic') and _static_flag(row)) or (name is not None and donor.read_name(row) != name) or (action == 'entity.static' and _static_flag(row) != op['static']):
            raise ValueError(f'实体 {key} 属性读回不符')
        if len(samples) < 3:
            samples.append({'id': key, 'template': tag, 'name': donor.read_name(row), 'position': list(coords[0]), 'rotation': list(coords[1]), 'scale': list(coords[2]), 'components': len(row.components)})
    return (data, {**details, 'count': len(check), 'ids': list(expected), 'sample': samples})


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    if type(op) is not dict or type(op.get('op')) is not str or op['op'] not in OPS:
        raise ValueError('未知地形或实体操作')
    if op['op'] in variable_ops.OPS:
        return variable_ops.apply(data, op)
    group, action = op['op'].split('.')
    if group == 'entity':
        result, info = _entities(data, op)
    elif action == 'create':
        _keys(op, {'op', 'id', 'name', 'delta'})
        level, creation = creator.plan_create(data, terrain_id=_int(op.get('id'), 'id'), name=_name(op.get('name')))
        result, info = _translate(level, creation['newTerrainIndex'], _vec(op.get('delta'), 'delta'))
        if info['terrainId'] != op['id'] or info['cells'] != creator.CELLS_PER_TERRAIN:
            raise ValueError('新增地形读回不符')
        info['name'] = creation['name']
    elif action == 'translate':
        _keys(op, {'op', 'terrain', 'delta'})
        index = _int(op.get('terrain', 0), 'terrain', 0)
        result, info = _translate(data, index, _vec(op.get('delta'), 'delta'))
    else:
        result, info = _edit_cells(data, op, _int(op.get('terrain', 0), 'terrain', 0), action)
    if result == data:
        raise ValueError('操作没有产生字节变化')
    return (result, info)
