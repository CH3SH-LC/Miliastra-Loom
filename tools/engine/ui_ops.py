from __future__ import annotations
from dataclasses import dataclass, replace
import math
import struct
import gil_container as g
_PLATFORMS = ('keyboard', 'touch', 'console', 'mobileController')
_RECT = {'offset': 504, 'size': 505, 'anchorMin': 502, 'anchorMax': 503, 'pivot': 506}
_TEXT_STYLE = {'background': (501, ('transparent', 'shadow')), 'align': (503, ('left', 'center', 'right')), 'verticalAlign': (504, ('top', 'middle', 'bottom'))}
OPS = {'ui.text.create': {'description': '在界面布局下新建文本框。默认在四种平台上居中，坐标为相对中心的偏移。可指定 guid 和 '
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


def _check(ok, reason):
    if not ok:
        raise ValueError(f'UI: {reason}')


def _int(n, v):
    return g.Field(n, g.WIRE_VARINT, value=v)


def _msg(n, *fields):
    return g.Field(n, g.WIRE_LENGTH, data=g.encode_fields(fields))


def _string(n, s):
    return g.Field(n, g.WIRE_LENGTH, data=s.encode('utf-8'))


def _one(fields, number, wire=g.WIRE_LENGTH, optional=False):
    matches = g._all(fields, number)
    if not matches and optional:
        return None
    _check(len(matches) == 1 and matches[0].wire_type == wire, f'字段 {number} 缺失、重复或类型错误')
    return matches[0]


def _num(fields, number, default=None):
    f = _one(fields, number, g.WIRE_VARINT, default is not None)
    return f.value if f is not None else default


def _sub(parts, old, new):
    return [new if p is old else p for p in parts]


def _replace_path(parts, path, leaf):
    old = _one(parts, path[0], g.WIRE_LENGTH if len(path) > 1 else leaf.wire_type)
    new = _msg(old.number, *_replace_path(old.children(), path[1:], leaf)) if len(path) > 1 else leaf
    return _sub(parts, old, new)


def _packed(parts, n):
    out = []
    for field in g._all(parts, n):
        raw = field.data
        _check(raw is not None, '控件列表需要 packed GUID')
        offset = 0
        while offset < len(raw):
            v, offset = g._read_varint(raw, offset)
            out.append(v)
    _check(len(out) == len(set(out)), '控件列表有重复 GUID')
    return out


def _component(parts, tag):
    return [p for p in g._all(parts, 505) if g._first(p.children(), tag)]


def _unique(rows, what):
    _check(len(rows) == 1, f'{what} 需要唯一匹配，找到 {len(rows)} 项')
    return rows[0]


@dataclass
class Control:
    wrapper: g.Field
    guid: int
    parent: int
    children: list[int]
    layout: bool
    name: str
    custom: bool


def _parse_control(row):
    parts = row.children()
    infos = [i.children() for i in g._all(parts, 502)]
    own = [i for i in infos if g._first(i, 11)]
    name, transform = (_component(parts, 12), _component(parts, 11))
    if not (own and name and transform):
        return None
    guid = _num(parts, 501)
    info = _unique(own, '标识块')
    _check(0 < guid <= 4294967295 and _num(_one(info, 11).children(), 501) == guid, f'控件 {guid} 的标识不匹配')
    title = _unique(name, '名称块').children()
    block = _unique(transform, '变换块').children()
    inner = _one(block, 11).children()
    kind = _num(inner, 501, 0)
    if kind not in (1, 2) or (_num(info, 501, 0), _num(info, 502, 0)) != (1, 5) or (_num(title, 501, 0), _num(title, 502, 0)) != (2, 15) or ((_num(block, 501, 0), _num(block, 502, 0)) != (1, 10 + kind)):
        return None
    _one(inner, 10 + kind)
    wrapper = _one(title, 12).children()
    name = _one(wrapper, 501).text() if wrapper else ''
    details = _one(block, 503).children()
    transform = _one(details, 13).children()
    if (_num(details, 501, 0), _num(details, 502, 0), _num(details, 503, 0)) != (4, 10 + kind, 1):
        return None
    _check(_num(transform, 501) == kind, '变换类型与详情不一致')
    _one(transform, 10 + kind)
    for component in g._all(parts, 505):
        detail = _one(component.children(), 503, optional=True)
        ref = _one(detail.children(), 504, optional=True) if detail else None
        if ref:
            owner = ref.children()
            _check((_num(owner, 2), _num(owner, 3), _num(owner, 4)) == (1, 8, guid), f'控件 {guid} 的组件引用不匹配')
    layout = any((g._first(p, 15) and _num(p, 501, 0) == 5 and (_num(p, 502, 0) == 7) for p in infos))
    return Control(row, guid, _num(parts, 504, 0), _packed(parts, 503), layout, name, kind == 2)


def _tree(data):
    container = g.decode_container(data)
    _check(container.subtype == g.SUBTYPE_LEVEL, '需要关卡文件')
    root = g.parse_fields(container.payload)
    group = _one(root, 9, optional=True)
    section = group.children() if group else []
    nodes = {}
    for row in g._all(section, 502):
        ctrl = _parse_control(row)
        if ctrl is None:
            return (root, section, {})
        _check(ctrl.guid not in nodes, f'控件 {ctrl.guid} 重复')
        nodes[ctrl.guid] = ctrl
    if nodes:
        roots = _packed(section, 501)
        _check(set(roots) == {i for i, c in nodes.items() if not c.parent}, '根控件索引不完整')
        visited = set()
        while roots:
            guid = roots.pop()
            _check(guid not in visited, '控件层次循环或重复挂载')
            visited.add(guid)
            for child in nodes[guid].children:
                _check(child in nodes and nodes[child].parent == guid, f'控件 {child} 父子关系不符')
                roots.append(child)
        _check(len(visited) == len(nodes), '存在孤立控件或父子循环')
    return (root, section, nodes)


def ui_guids(data: bytes) -> set[int]:
    return set(_tree(data)[2])


def _vector(key, value):
    _check(isinstance(value, list) and len(value) == 2, f'{key} 需要二维向量')
    result = []
    for x in value:
        _check(type(x) in (int, float) and abs(x) <= 3.4028234663852886e+38, f'{key} 数值无效')
        f = struct.unpack('<f', struct.pack('<f', x))[0]
        _check(math.isfinite(f) and (x == 0 or f != 0), '坐标超出单精度范围')
        _check(key != 'size' or f > 0, '控件尺寸必须为正')
        _check(key not in ('anchorMin', 'anchorMax', 'pivot') or 0 <= f <= 1, '锚点与轴心需要在 0..1')
        result.append(f)
    return result


def _vec(n, xy):
    return _msg(n, *(g.Field(i, g.WIRE_32BIT, value=struct.unpack('<I', struct.pack('<f', x))[0]) for i, x in enumerate(xy, 501) if x))


def _read_vec(f):
    coords = f.children()
    _check(all((c.number in (501, 502) for c in coords)), '二维坐标存在未知字段')
    fields = [_one(coords, i, g.WIRE_32BIT, optional=True) for i in (501, 502)]
    values = [struct.unpack('<f', struct.pack('<I', c.value))[0] if c else 0.0 for c in fields]
    _check(all((math.isfinite(v) for v in values)), '二维坐标包含非有限值')
    return values


def _read_rect(parts):
    result = {k: _read_vec(_one(parts, n)) for k, n in _RECT.items()}
    _check(all((lo <= hi for lo, hi in zip(result['anchorMin'], result['anchorMax']))), '锚点上下界颠倒')
    return result


def _platforms(block):
    transform = _one(_one(block.children(), 503).children(), 13).children()
    multi = _one(transform, 12).children()
    platforms = {}
    for p in g._all(multi, 501):
        index = _num(p.children(), 501, 0)
        _check(0 <= index < len(_PLATFORMS) and index not in platforms, '平台未知或重复')
        platforms[index] = p
    _check(platforms, '缺少自定义控件多端布局')
    return (multi, platforms)


def _textbox(parts):
    matches = []
    for p in g._all(parts, 505):
        info = p.children()
        details = _one(info, 503, optional=True)
        if details and g._first(details.children(), 19):
            inner = details.children()
            _check((_num(info, 501, 9), _num(info, 502, 25), _num(inner, 501, 10), _num(inner, 502, 25), _num(inner, 503, 1)) == (9, 25, 10, 25, 1), '文本块类型不匹配')
            matches.append(p)
    return _unique(matches, '文本框') if matches else None


def _styled_text(fields, op):
    for key, (tag, options) in _TEXT_STYLE.items():
        if key not in op:
            continue
        _check(op[key] in options, f'{key} 可选 {options}')
        old = _one(fields, tag, g.WIRE_VARINT, optional=True)
        _check(old is None or old.value in range(len(options)), f'不支持原有 {key} 编码')
        if old is not None:
            fields = [f for f in fields if f is not old]
        code = options.index(op[key])
        if code:
            pos = next((i for i, f in enumerate(fields) if f.number > tag), len(fields))
            fields = [*fields[:pos], _int(tag, code), *fields[pos:]]
    return fields


def _progress(parts):
    bars = _component(parts, 20)
    if not bars:
        return False
    bar = _unique(bars, '进度条').children()
    info = _one(bar, 503).children()
    return bool(g._first(info, 20)) and (_num(bar, 501, 0), _num(bar, 502, 0), _num(info, 501, 0), _num(info, 502, 0), _num(info, 503, 0)) == (10, 26, 11, 26, 1)


def _summary(control):
    parts = control.wrapper.children()
    row = {'guid': control.guid, 'parentGuid': control.parent or None, 'name': control.name, 'type': 'layout' if control.layout else 'builtin' if control.parent else 'root'}
    if control.custom:
        box = _textbox(parts)
        row['type'] = 'text' if box else 'progress' if _progress(parts) else 'custom'
        if box:
            text = _one(_one(box.children(), 503).children(), 19).children()
            row.update(text=_one(_one(text, 505).children(), 501).text(), fontSize=_num(text, 502))
            for key, (tag, options) in _TEXT_STYLE.items():
                value = _num(text, tag, 0)
                if value in range(len(options)):
                    row[key] = options[value]
        _, platforms = _platforms(_unique(_component(parts, 11), '变换块'))
        row['rects'] = {_PLATFORMS[i]: _read_rect(_one(p.children(), 502).children()) for i, p in platforms.items()}
    return row


def inspect(data):
    return [_summary(c) for c in _tree(data)[2].values()]


def _leaf(guid, parent, kind, op, rects=None):
    scale = _msg(501, *(g.Field(n, g.WIRE_32BIT, value=1065353216) for n in (1, 2, 3)))
    default = {'anchorMin': [0.5, 0.5], 'anchorMax': [0.5, 0.5], 'pivot': [0.5, 0.5], 'offset': [0, 0], 'size': [360, 60 if kind == 'text' else 24]}
    layouts = []
    for index, platform in enumerate(_PLATFORMS):
        _check(rects is None or platform in rects, '源控件缺少平台布局')
        original = rects[platform] if rects is not None else default
        vectors = [_vec(n, _vector(key, op.get(key, original[key]))) for key, n in sorted(_RECT.items(), key=lambda item: item[1])]
        rect = _msg(502, scale, *vectors)
        layouts.append(_msg(501, _int(501, index), rect) if index else _msg(501, rect))
    multi = _msg(12, *layouts, _int(502, 4))
    identity = _msg(502, _msg(11, _int(501, guid)), _int(501, 1), _int(502, 5))
    name = _msg(505, _msg(12, _string(501, op['name'])), _int(501, 2), _int(502, 15))
    ref = _msg(504, _int(2, 1), _int(3, 8), _int(4, guid))

    def data_part(tag, kind, code, child, inner):
        return _msg(505, tag, _int(501, kind), _int(502, code), _msg(503, child, _int(501, inner), _int(502, code), _int(503, 1), ref))
    style = _msg(14, _msg(15), _int(501, 5))
    mode = _int(501, 2)
    if kind == 'text':
        values = [_int(502, op.get('fontSize', 24)), _msg(505, _string(501, op['text']))]
        text = _msg(19, *_styled_text(values, op))
        body = data_part(_msg(19), 9, 25, text, 10)
    else:
        _check(kind == 'progress', '不支持此叶控件类型')
        bar = _msg(20, *(_msg(i, _int(501, 18446744073709551615)) for i in (504, 505, 506)))
        body = data_part(_msg(20), 10, 26, bar, 11)
    return _msg(502, _int(501, guid), identity, _int(504, parent), name, data_part(style, 4, 23, style, 5), data_part(_msg(11, _msg(12), mode), 1, 12, _msg(13, multi, mode), 4), body)


def _create(section, nodes, op):
    parent = op.get('parentGuid')
    kind = op['op'].split('.')[1]
    rects = None
    if op['op'] == 'ui.clone':
        source = nodes.get(op['sourceGuid'])
        _check(source and source.custom and (not source.children), '需要已有自定义叶控件')
        summary = _summary(source)
        parent, kind, rects = (source.parent, summary['type'], summary['rects'])
        expected = _leaf(source.guid, parent, kind, summary, rects)
        _check(expected.data == source.wrapper.data, '源控件含额外配置、绑定或未知字段，不可安全复制')
        op = {**{key: summary[key] for key in ('text', 'fontSize', *_TEXT_STYLE) if key in summary}, **op}
    layout = _unique([n for n in nodes.values() if n.layout and (not n.parent) and (parent is None or n.guid == parent)], '目标布局')
    guid = op.get('guid', max(nodes) + 1)
    _check(1073741824 < guid < 1077936128 and guid not in nodes, '控件 GUID 重复或不在本地控件编号段')
    control = _leaf(guid, layout.guid, kind, op, rects)
    content = layout.wrapper.children()
    ids = _one(content, 503, optional=True)
    if ids:
        content = _sub(content, ids, replace(ids, data=ids.data + g.write_varint(guid)))
    else:
        pos = next((i for i, part in enumerate(content) if part.number == 505))
        content.insert(pos, g.Field(503, g.WIRE_LENGTH, data=g.write_varint(guid)))
    result = _sub(section, layout.wrapper, _msg(502, *content))
    result.insert(max((i for i, p in enumerate(result) if p.number == 502)) + 1, control)
    return (result, guid)


def _edit_rect(parts, op):
    component = _unique(_component(parts, 11), '变换块')
    multi, platforms = _platforms(component)
    platform = op.get('platform', 'all')
    _check(platform in ('all', *_PLATFORMS), '不支持的平台')
    patch = {k: _vector(k, op[k]) for k in _RECT if k in op}
    _check(patch, '请提供至少一项布局参数')
    targets = list(platforms) if platform == 'all' else [_PLATFORMS.index(platform)]
    for i in targets:
        _check(i in platforms, '目标平台不在现有布局中')
        p = platforms[i]
        pdata = p.children()
        rect = _one(pdata, 502)
        fields = rect.children()
        _read_rect(fields)
        for k, xy in patch.items():
            fields = _sub(fields, _one(fields, _RECT[k]), _vec(_RECT[k], xy))
        _read_rect(fields)
        multi = _sub(multi, p, _msg(501, *_sub(pdata, rect, _msg(502, *fields))))
    new_component = _replace_path(component.children(), [503, 13, 12], _msg(12, *multi))
    return _sub(parts, component, _msg(505, *new_component))


def apply(data, op):
    key = op['op']
    spec = OPS[key]
    _check(set(spec['required']) <= op.keys(), f'{key} 缺少必要输入')
    _check(not op.keys() - {'op', *spec['required'], *spec['optional']}, f'{key} 有未知输入')
    for k in ('guid', 'parentGuid', 'sourceGuid', 'fontSize'):
        if k in op:
            _check(type(op[k]) is int and 0 < op[k] <= 2147483647, f'{k} 需要正整数')
    if 'name' in op:
        _check(isinstance(op['name'], str) and op['name'].strip() and op['name'].isprintable(), '名称无效')
    if 'text' in op:
        _check(isinstance(op['text'], str) and '\x00' not in op['text'], '文本要求字符串且不能包含空字符')
    root, section, nodes = _tree(data)
    _check(nodes, '此关卡没有可识别的 UI 层次')
    if key in ('ui.text.create', 'ui.progress.create', 'ui.clone'):
        changed, guid = _create(section, nodes, op)
    else:
        guid = op['guid']
        _check(guid in nodes, f'控件 {guid} 不存在')
        ctrl = nodes[guid]
        parts = ctrl.wrapper.children()
        if key == 'ui.rename':
            _check(ctrl.parent or ctrl.layout, '不可修改内部层次根')
            title = _unique(_component(parts, 12), '名称块')
            new = _replace_path(title.children(), [12, 501], _string(501, op['name']))
            parts = _sub(parts, title, _msg(505, *new))
        elif key == 'ui.text':
            _check(ctrl.custom and op.keys() & set(spec['optional']), '需要自定义文本框和至少一项文本参数')
            box = _textbox(parts)
            _check(box is not None, '目标控件不是文本框')
            changed_box = box.children()
            if 'text' in op:
                changed_box = _replace_path(changed_box, [503, 19, 505, 501], _string(501, op['text']))
            if 'fontSize' in op:
                changed_box = _replace_path(changed_box, [503, 19, 502], _int(502, op['fontSize']))
            if op.keys() & _TEXT_STYLE.keys():
                values = _one(_one(changed_box, 503).children(), 19).children()
                changed_box = _replace_path(changed_box, [503, 19], _msg(19, *_styled_text(values, op)))
            parts = _sub(parts, box, _msg(505, *changed_box))
        else:
            _check(key == 'ui.rect' and ctrl.custom, '只可调整自定义控件布局')
            parts = _edit_rect(parts, op)
        changed = _sub(section, ctrl.wrapper, _msg(502, *parts))
    out = g.encode_container(g.Container(g.SUBTYPE_LEVEL, g.encode_fields(_sub(root, _one(root, 9), _msg(9, *changed)))))
    _check(out != data, '没有产生变化')
    checked = _tree(out)[2]
    _check(checked.keys() == nodes.keys() | {guid}, '控件集合读回异常')
    result = _summary(checked[guid])
    for k in ('name', 'text', 'fontSize', 'parentGuid', *_TEXT_STYLE):
        if k in op:
            _check(result[k] == op[k], f'{k} 读回不匹配')
    for k in op.keys() & _RECT.keys():
        for platform, rect in result['rects'].items():
            if op.get('platform', 'all') in (platform, 'all'):
                _check(rect[k] == _vector(k, op[k]), f'{k} 读回不匹配')
    return (out, result)
