from __future__ import annotations
from contracts import load, pairs
import math
import struct
from dataclasses import replace
import dictionary_edit as maps
import field15_edit as records
import gil_container as g
import level_directory as directory
import level_settings as settings
import template_edit as templates
import ui_ops
_STATS = {'hp': 1, 'attack': 2, 'defense': 3, 'stamina': 5}
_BEYOND_STAMINA_GUARD = 300
OPS = {'level.rename': {'description': '修改关卡文件内的名称，保留关卡 ID，不修改玩家档目录。', 'required': ['name'], 'optional': []},
 'level.extent': {'description': '设置以原点为中心的场景范围，size 是 X、Y、Z 全尺寸，均为正数。',
                  'required': ['size'],
                  'optional': []},
 'faction.rename': {'description': '按现有阵营编号改名，保留队伍与标识。', 'required': ['index', 'name'], 'optional': []},
 'spawn.rename': {'description': '按现有出生点编号改名，保留预设点引用。', 'required': ['index', 'name'], 'optional': []},
 'preset.update': {'description': '更新现有预设点的名称或位置，至少提供一项。不移动地形。',
                   'required': ['id'],
                   'optional': ['name', 'position']},
 'tab.create': {'description': '新建关卡目录中的空页签，可省略 tabId 自动分配。',
                'required': ['name'],
                'optional': ['tabId']},
 'tab.rename': {'description': '修改指定关卡目录页签名称。', 'required': ['tabId', 'name'], 'optional': []},
 'tab.remove': {'description': '删除指定空页签，含成员的页签拒绝删除。', 'required': ['tabId'], 'optional': []},
 'tab.move': {'description': '移动目录成员至空页签或同组页签，保留成员数据。',
              'required': ['tabId', 'toTabId', 'group', 'memberId'],
              'optional': []},
 'dictionary.set': {'description': '批量写关卡 14.1 无符号整数字典，已有键更新，新键插入。此表有系统用途，不可用作玩法变量或节点的字典输入。',
                    'required': ['entries'],
                    'optional': []},
 'template.clone': {'description': '复制关卡内同类型的配置记录和原有参数，如道具、货币、职业、背包。可省略 id 自动分配。已知分类沿用原页签，引用的其他资源保持共享。',
                    'required': ['sourceId', 'name'],
                    'optional': ['id']},
 'template.rename': {'description': '修改已有配置记录的显示名，保留 ID 和参数。',
                     'required': ['id', 'name'],
                     'optional': []},
 'combat.stats': {'description': '按自定义职业 ID '
                                 '设置基础生命、攻击、防御、体力或同关卡成长曲线，至少提供一项。数值非负，生命必须为正。超限模式新增职业或修改体力时，按默认职业保守限制体力不超过 '
                                 '300。',
                  'required': ['id'],
                  'optional': ['hp', 'attack', 'defense', 'stamina', 'growthCurveId']},
 'ui.text.create': {'description': '在界面布局下新建文本框。默认在四种平台上居中，坐标为相对中心的偏移。可指定 guid 和 '
                                   'parentGuid，省略时分配新编号并使用唯一布局。文字水平对齐 align 可选 left、center、right，垂直对齐 '
                                   'verticalAlign 可选 top、middle、bottom。背景 background 可选 transparent（透明）或 '
                                   'shadow（半透明黑底）。',
                    'required': ['name', 'text'],
                    'optional': ['guid',
                                 'parentGuid',
                                 'fontSize',
                                 'offset',
                                 'size',
                                 'background',
                                 'align',
                                 'verticalAlign']},
 'ui.progress.create': {'description': '新建未绑定变量的进度条，默认四端居中。此操作只创建控件与布局。',
                        'required': ['name'],
                        'optional': ['guid', 'parentGuid', 'offset', 'size']},
 'ui.clone': {'description': '在同一布局下复制标准文本框或未绑定进度条，保留各平台布局，可统一覆盖偏移和尺寸。只接受可完整重建的叶控件。组、外部绑定、附加样式或未知字段会被拒绝。',
              'required': ['sourceGuid', 'name'],
              'optional': ['guid', 'offset', 'size']},
 'ui.rename': {'description': '按 GUID 修改控件在编辑器中的名称，不影响文本框显示内容。',
               'required': ['guid', 'name'],
               'optional': []},
 'ui.text': {'description': '按 GUID 修改自定义文本框的文本、字号、对齐或背景，未指定的样式不变。文字水平对齐 align 可选 left、center、right，垂直对齐 '
                            'verticalAlign 可选 top、middle、bottom。背景 background 可选 transparent（透明）或 '
                            'shadow（半透明黑底）。',
             'required': ['guid'],
             'optional': ['text', 'fontSize', 'background', 'align', 'verticalAlign']},
 'ui.rect': {'description': '修改自定义控件的偏移、尺寸、锚点、轴心，均为二维向量。平台可选 '
                            'all、keyboard、touch、console、mobileController，默认 all。',
             'required': ['guid'],
             'optional': ['platform', 'offset', 'size', 'anchorMin', 'anchorMax', 'pivot']}}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _uint(value, label, minimum=1):
    _require(type(value) is int and minimum <= value <= 4294967295, f'{label} 需要 {minimum} 到 4294967295 的整数')
    return value


def _float(value, label):
    _require(type(value) in (float, int), f'{label} 需要数字')
    try:
        rounded = struct.unpack('<f', struct.pack('<f', value))[0]
    except (OverflowError, struct.error):
        raise ValueError(f'{label} 超出单精度范围') from None
    _require(math.isfinite(rounded) and (rounded != 0 or value == 0), f'{label} 超出单精度范围')
    return rounded


def _vector(value, label):
    _require(isinstance(value, list) and len(value) == 3, f'{label} 需要 [x, y, z]')
    return [_float(n, label) for n in value]


def _one(items, label):
    hits = list(items)
    _require(len(hits) == 1, f'{label} 需要唯一匹配，实际找到 {len(hits)} 个')
    return hits[0]


def _field(parts, number, wire=g.WIRE_LENGTH):
    part = _one((p for p in parts if p.number == number), f'字段 {number}')
    _require(part.wire_type == wire, f'字段 {number} 的类型与已有样本不符')
    return part


def _edit(parts, number, data):
    child = _field(parts, number)
    return g.encode_fields([replace(p, data=data) if p is child else p for p in parts])


def _payload(data):
    container = g.decode_container(data)
    _require(container.subtype == g.SUBTYPE_LEVEL, '仅支持关卡文件')
    return container.payload


def _wrap(payload):
    return g.encode_container(g.Container(g.SUBTYPE_LEVEL, payload))


def _read_vec(raw):
    result = [0.0, 0.0, 0.0]
    seen = set()
    for p in g.parse_fields(raw):
        _require(p.number in (1, 2, 3) and p.number not in seen and (p.wire_type == g.WIRE_32BIT), '坐标结构与样本不符')
        seen.add(p.number)
        result[p.number - 1] = _float(settings.float32(p.value), '坐标')
    return result


def _level(data, op):
    payload = _payload(data)
    if op['op'] == 'level.rename':
        _field(g.parse_fields(payload), 2)
        level = g.parse_level(payload, 0, allow_mismatch=True)
        new = _wrap(g.build_level(replace(level, name=op['name'])))
        result = g.parse_level(_payload(new), 0, allow_mismatch=True)
        _require(result.name == op['name'] and result.level_id == level.level_id, '关卡名称读回失败')
        return (new, {'name': result.name})
    size = _vector(op['size'], 'size')
    _require(min(size) > 0, '场景尺寸必须为正')
    current = settings.parse_level_settings(payload, 0)
    root = g.parse_fields(settings.replace_extent(current, *size))
    fields = _field(root, 11).children()
    basic = _field(fields, 1).children()
    _read_vec(_field(basic, 2).data)
    basic_raw = _edit(basic, 2, _field(basic, 1).data)
    new = _wrap(_edit(root, 11, _edit(fields, 1, basic_raw)))
    after = settings.parse_level_settings(_payload(new), 0)
    _require(after.extent and _read_vec(after.extent.raw) == _read_vec(after.basic.custom_range_bytes) == size, '场景范围双向量不一致')
    return (new, {'size': size})
_RECORDS = {'faction.rename': (2, 1, 2, 1, 'index'), 'spawn.rename': (3, 2, 1, 501, 'index'), 'preset.update': (5, 1, 1, 501, 'id')}


def _setting_record(data, op):
    site, tag, key, name_field, selector = _RECORDS[op['op']]
    ident = op[selector]
    _require('name' in op or 'position' in op, '请提供 name 或 position')

    def locate(blob):
        root = g.parse_fields(_payload(blob))
        fields = _field(root, 11).children()
        section = _field(fields, site).children()
        record = _one((r for r in section if r.number == tag and _field(r.children(), key, g.WIRE_VARINT).value == ident), f'{selector}={ident}')
        return (root, fields, section, record)
    root, fields, section, record = locate(data)
    raw = record.data
    if 'name' in op:
        raw = _edit(record.children(), name_field, op['name'].encode())
    if 'position' in op:
        position = _vector(op['position'], 'position')
        _read_vec(_field(record.children(), 2).data)
        coords = g.parse_fields(settings._vec3_bytes(*position))
        raw = _edit(g.parse_fields(raw), 2, g.encode_fields([p for p in coords if p.value]))
    changed = g.encode_fields([replace(p, data=raw) if p is record else p for p in section])
    new = _wrap(_edit(root, 11, _edit(fields, site, changed)))
    parts = locate(new)[-1].children()
    out = {selector: ident, 'name': _field(parts, name_field).text()}
    _require('name' not in op or out['name'] == op['name'], '设置名称读回失败')
    if site == 5:
        out['position'] = _read_vec(_field(parts, 2).data)
        _require('position' not in op or out['position'] == position, '预设点坐标读回失败')
    return (new, out)


def _tabs(data):
    entries, defects = directory._scan_payload(_payload(data))
    _require(all((d.code == directory.MISSING_ENTRY_ID for d in defects)), '页签目录不完整或编号重复')
    return entries


def _tab_write(data, entries, changed):
    root = g.parse_fields(_payload(data))
    new = _wrap(_edit(root, 6, g.encode_fields(changed)))
    after = _tabs(new)
    anonymous = lambda tabs: [g.encode_fields(t.raw) for t in tabs if t.entry_id is None]
    _require(anonymous(after) == anonymous(entries), '无编号页签发生变化')
    return (new, after)


def _tab_body(entry, body):
    return g.Field(1, g.WIRE_LENGTH, data=_edit(entry.raw, 3, g.encode_fields(body)))


def _get_tab(entries, tab_id):
    return _one((e for e in entries if e.entry_id == tab_id), f'页签 {tab_id}')


def _tab(data, op):
    entries = _tabs(data)
    children = _field(g.parse_fields(_payload(data)), 6).children()
    action = op['op']
    ids = {e.entry_id for e in entries if e.entry_id is not None}
    if action == 'tab.create':
        ident = _uint(op.get('tabId', max(ids, default=0) + 1), 'tabId')
        _require(ident not in ids, f'页签 {ident} 已存在')
        children.append(directory.build_directory_entry(ident, op['name']))
    else:
        ident = op['tabId']
        tab = _get_tab(entries, ident)
        body = _field(tab.raw, 3).children()
        if action == 'tab.rename':
            changed = _edit(body, 1, op['name'].encode())
            children[tab.index] = _tab_body(tab, g.parse_fields(changed))
        elif action == 'tab.remove':
            _require(not tab.members, '只能删除空页签')
            del children[tab.index]
        else:
            target = _get_tab(entries, op['toTabId'])
            _require(ident != target.entry_id, '目标页签与原页签相同')
            group, mid = (op['group'], op['memberId'])
            _require(all((m.group == group and m.member_id != mid for m in target.members)), '目标页签成员类别冲突或重复')
            member = _one((m for m in body if m.number == 5 and _field(m.children(), 1, g.WIRE_VARINT).value == group and (_field(m.children(), 2, g.WIRE_VARINT).value == mid)), '目录成员')
            children[tab.index] = _tab_body(tab, [m for m in body if m is not member])
            children[target.index] = _tab_body(target, _field(target.raw, 3).children() + [member])
    new, after = _tab_write(data, entries, children)
    if action == 'tab.remove':
        _require(all((e.entry_id != ident for e in after)), '删除页签读回失败')
        return (new, {'removedTabId': ident})
    if action == 'tab.move':
        row = directory.Member(group, mid)
        _require(row not in _get_tab(after, ident).members and _get_tab(after, target.entry_id).members.count(row) == 1, '目录成员移动读回失败')
        return (new, {'tabId': target.entry_id, 'group': group, 'memberId': mid})
    result = _get_tab(after, ident)
    _require(result.name == op['name'], '页签名称读回失败')
    return (new, {'tabId': ident, 'name': result.name})


def _dictionary(data, op):
    rows = op['entries']
    _require(isinstance(rows, list) and rows, 'entries 应为非空键值对列表')
    _field(g.parse_fields(_payload(data)), 14)
    before = maps.read_table(data, '14.1').entries
    existing = {e.key: e.value for e in before}
    _require(len(existing) == len(before), '原字典中存在重复键')
    patch = {}
    for entry in rows:
        _require(isinstance(entry, dict) and set(entry) == {'key', 'value'}, '仅接受 key 和 value')
        key = _uint(entry['key'], 'key', 0)
        _require(key not in patch, f'重复键 {key}')
        patch[key] = _uint(entry['value'], 'value', 0)
    for key, value in patch.items():
        write = maps.update_entry if key in existing else maps.insert_entry
        data = write(data, '14.1', key, value).blob
    after = maps.read_table(data, '14.1').entries
    _require({e.key: e.value for e in after} == existing | patch, '字典读回失败')
    return (data, {'site': '14.1', 'count': len(after), 'entries': [{'key': e.key, 'value': e.value} for e in after if e.key in patch]})
_KINDS = {4: (4, 10), 5: (5, 12), 7: (7, 24), 8: (9, 39), 10: (11, 41), 11: (12, 42), 14: (16, 43), 15: (17, 48), 20: (22, 51), 27: (26, 70)}
_GROUPS = {4: 1800, 8: 3100, 10: 3700, 11: 3800, 27: 5400}


def _template(data, ident):
    t = _one((t for t in templates.read_templates(data) if t.template_id == ident), f'配置 {ident}')
    kind, component = _KINDS.get(t.id_type, (None, None))
    _require(kind is not None and t.kind == kind and (component in t.component_kinds) and (t.component_kinds.count(1) == 1) and (t.name is not None), f'配置 {ident} 的类型 {t.id_type} 缺少匹配的真实配置结构')
    return t


def _copy_membership(data, source, ident):
    group = _GROUPS.get(source.id_type)
    if group is None:
        return (data, None)
    entries = _tabs(data)
    donor = directory.Member(group, source.template_id)
    new_member = directory.Member(group, ident)
    _require(all((new_member not in e.members for e in entries)), '目标配置 ID 已有页签引用')
    sources = [e for e in entries if donor in e.members]
    if not sources:
        return (data, None)
    tab = _one(sources, '配置所在页签')
    _require(tab.entry_id is not None and tab.members.count(donor) == 1, '配置页签索引不明确')
    children = _field(g.parse_fields(_payload(data)), 6).children()
    body = _field(tab.raw, 3).children()
    member = g.Field(5, g.WIRE_LENGTH, data=g.encode_fields([g.Field(1, g.WIRE_VARINT, value=group), g.Field(2, g.WIRE_VARINT, value=ident)]))
    children[tab.index] = _tab_body(tab, body + [member])
    new, after = _tab_write(data, entries, children)
    _require(_get_tab(after, tab.entry_id).members == tab.members + [new_member], '页签引用读回失败')
    return (new, tab.entry_id)


def _asset(data, op):
    source = _template(data, op.get('sourceId', op.get('id')))
    blocks = g._all(source.fields, 4)
    bi = source.component_kinds.index(1)
    block = blocks[bi].children()
    named = _edit(_field(block, 11).children(), 1, op['name'].encode())
    renamed = records.replace_record_payload(data, source.template_id, named, block_index=bi, payload_field=11).blob
    ident = source.template_id
    result = {}
    if op['op'] == 'template.clone':
        existing = [t.template_id for t in templates.read_templates(data) if t.id_type == source.id_type]
        ident = op.get('id', max(existing) + 1)
        _require(templates.id_type(ident) == source.id_type, '配置克隆仅支持同类型 ID')
        donor = _template(renamed, source.template_id)
        entry = templates.clone_entry(donor.entry_bytes, template_id=ident)
        new = records.append_record(data, ident, entry=entry).blob
        new, result['tabId'] = _copy_membership(new, source, ident)
        _require(_template(new, source.template_id).entry_bytes == source.entry_bytes, '原配置被修改')
        _require(_template(new, ident).entry_bytes == entry, '克隆配置读回不一致')
    else:
        new = renamed
    t = _template(new, ident)
    _require(t.name == op['name'], '配置名称读回失败')
    if op['op'] == 'template.clone' and t.id_type == 4 and (t.kind == 4):
        _check_stamina(new, ident, _read_stats(t)['stamina'])
    return (new, {**result, 'id': ident, 'name': t.name, 'idType': t.id_type})


def _stat_block(t):
    _require(t.id_type == 4 and t.component_kinds.count(10) == 1, '需要带属性块的职业配置')
    index = t.component_kinds.index(10)
    payload = _field(g._all(t.fields, 4)[index].children(), 18).children()
    return (index, payload, _field(payload, 1).children())


def _read_stats(t):
    fields = _stat_block(t)[2]
    values = {k: settings.float32(_field(fields, n, g.WIRE_32BIT).value) for k, n in _STATS.items()}
    if g._all(fields, 501):
        values['growthCurveId'] = _field(fields, 501, g.WIRE_VARINT).value
    return values


def _stamina_warning(ident, value):
    return f'职业 {ident} 的最大体力值 {value:g} 超出超限模式的保守写入范围。建议沿用默认职业体力 {_BEYOND_STAMINA_GUARD}，已知 560 实测被编辑器拒绝。'


def _check_stamina(data, ident, value):
    if not g._all(g.parse_fields(_payload(data)), 42):
        _require(0 <= value <= _BEYOND_STAMINA_GUARD, _stamina_warning(ident, value))


def _combat(data, op):
    career = _template(data, op['id'])
    bi, payload, fields = _stat_block(career)
    expected = _read_stats(career)
    updates = {}
    for name, number in _STATS.items():
        if name in op:
            v = _float(op[name], name)
            _require(v >= 0 and (name != 'hp' or v > 0), f'职业属性 {name} 数值无效')
            if name == 'stamina':
                _check_stamina(data, career.template_id, v)
            expected[name] = v
            updates[number] = struct.unpack('<I', struct.pack('<f', v))[0]
    if 'growthCurveId' in op:
        curve = _template(data, op['growthCurveId'])
        _require(curve.id_type == 5 and 'growthCurveId' in expected, '需要同档成长曲线及已有引用')
        updates[501] = expected['growthCurveId'] = curve.template_id
    _require(updates, '需要至少一项职业属性')
    raw = g.encode_fields([replace(f, value=updates[f.number]) if f.number in updates else f for f in fields])
    new = records.replace_record_payload(data, career.template_id, _edit(payload, 1, raw), block_index=bi, payload_field=18).blob
    stats = _read_stats(_template(new, career.template_id))
    _require(stats == expected, '职业属性读回失败')
    return (new, {'id': career.template_id, **stats})
_HANDLERS = {'level': _level, 'tab': _tab, 'dictionary': _dictionary, 'template': _asset, 'combat': _combat, 'spawn': _setting_record, 'preset': _setting_record, 'faction': _setting_record}


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    _require(isinstance(op, dict) and isinstance(op.get('op'), str) and (op['op'] in OPS), '未知关卡设置操作')
    key = op['op']
    if key in ui_ops.OPS:
        return ui_ops.apply(data, op)
    schema = OPS[key]
    missing = set(schema['required']) - set(op)
    unknown = set(op) - {'op', *schema['required'], *schema['optional']}
    _require(not missing, f'{key} 缺少参数 {sorted(missing)}')
    _require(not unknown, f'{key} 不支持参数 {sorted(unknown)}')
    if 'name' in op:
        name = op['name']
        _require(isinstance(name, str) and name.strip() and all((ch.isprintable() for ch in name)), '名称须为非空可显示文本')
    for field in {'id', 'sourceId', 'index', 'tabId', 'toTabId', 'group', 'memberId', 'growthCurveId'} & set(op):
        _uint(op[field], field)
    _payload(data)
    new, readback = _HANDLERS[key.split('.')[0]](data, op)
    _require(new != data, f'{key} 没有产生变化')
    return (new, readback)


def inspect(data: bytes) -> dict:
    payload = _payload(data)
    fields = g.parse_fields(payload)
    config = settings.parse_level_settings(payload, 0)
    tabs, defects = directory._scan_payload(payload)
    items = templates.read_templates(data) if g._all(fields, 15) else []
    careers, warnings = ([], [])
    for t in items:
        if t.id_type == 4 and t.kind == 4:
            try:
                stats = _read_stats(t)
                careers.append({'id': t.template_id, **stats})
                if not g._all(fields, 42) and (not 0 <= stats['stamina'] <= _BEYOND_STAMINA_GUARD):
                    warnings.append(_stamina_warning(t.template_id, stats['stamina']))
            except ValueError:
                careers.append({'id': t.template_id, 'unsupportedShape': True})
    points = []
    for rec in config.preset_points:
        row = {'name': rec.name}
        parts = g.parse_fields(rec.raw)
        if rec.site_field == 5:
            row.update(kind='preset', id=rec.level_ref)
            if len(g._all(parts, 3)) == 1 and g._first(parts, 3).data == b'':
                row['defaultDirection'] = True
            try:
                row['position'] = _read_vec(_field(parts, 2).data)
            except ValueError:
                row['unsupportedShape'] = True
        else:
            number = g._first(parts, 1)
            row.update(kind='spawn', index=number.value if number else None, pointId=rec.level_ref)
        points.append(row)
    return {'uiControls': ui_ops.inspect(data), 'extent': _read_vec(config.extent.raw) if config.extent else None, 'factions': [{'index': f.index, 'name': f.name} for f in config.factions], 'presetPoints': points, 'tabs': [{'tabId': e.entry_id, 'name': e.name, 'memberCount': len(e.members), 'members': [{'group': m.group, 'memberId': m.member_id} for m in e.members[:8]]} for e in tabs], 'tabWarnings': [d.code for d in defects], 'templates': [{'id': t.template_id, 'idType': t.id_type, 'name': t.name} for t in items], 'combat': careers, 'combatWarnings': warnings, 'dictionaries': [{'site': '14.1', 'count': maps.read_table(data, '14.1').entryCount}] if g._all(fields, 14) else []}
