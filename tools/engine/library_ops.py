from __future__ import annotations
from contracts import load, pairs
from dataclasses import replace
import gil_container as g
import graph_ops as graph
import world_ops as w
import system_ops as s
from graph_ops import _m, _v
OBJECT, DEPLOY, RENAME = ('library.object', 'library.deploy', 'library.rename')
OPS = {'library.object': {'description': '从本关未挂图的动态物件建立自定义物件元件和独立预览，保留原场景物件。',
                    'required': ['source', 'id', 'previewId', 'name'],
                    'optional': []},
 'library.deploy': {'description': '按本关自定义物件元件编号布设关联实例。位置必填，允许覆盖旋转和缩放。',
                    'required': ['source', 'id', 'position'],
                    'optional': ['rotation', 'scale']},
 'library.rename': {'description': '同步修改元件、预览和同名实例，保留单独改名的场景实例。',
                    'required': ['id', 'name'],
                    'optional': []}}
_member = s.directory.Member


def _id(parts, k=1):
    return s._field(parts, k, 0).value


def _kind(part):
    return _id(part.children())


def _rows(root, k):
    return g._all(s._field(root, k).children(), 1)


def _object_id(n):
    return w._int(n, '物件编号', 1077936129, 1082130431)


def _name(name):
    s._require(w._name(name).isprintable() and len(name) <= 20, '元件名只支持 1–20 个可打印字符')
    return name


def _ref(row):
    one = s._field(row.children(), 2).children()
    return _id(one) if len(one) == 1 else None


def _table(root, k, rows):
    return g.parse_fields(s._edit(root, k, g.encode_fields(rows)))


def _add(root, k, new):
    return _table(root, k, [*s._field(root, k).children(), new])


def _register(root, tabs, entry, *refs):
    tab = s._get_tab(tabs, entry)
    rows = s._field(root, 6).children()
    additions = [_m(5, _v(1, group), _v(2, x)) for group, x in refs]
    rows[tab.index] = s._tab_body(tab, s._field(tab.raw, 3).children() + additions)
    return _table(root, 6, rows)


def _definition(preview):
    parts = preview.children()
    values = [replace(x, number=x.number + 1) for x in parts if x.number in (5, 6, 7) and (not (x.number == 5 and _kind(x) in (19, 52)))]
    return _m(1, _v(1, _ref(preview)), _v(2, _id(parts, 8)), *values, _v(10, 1))


def _title(row):
    key = s._one((f for f in g._all(row.children(), 5) if _kind(f) == 1), '名称组件')
    return s._field(s._field(key.children(), 11).children(), 1).data.decode()


def _bindings(root, tabs, ident):
    _object_id(ident)
    pref = s._one((row for row in _rows(root, 4) if _kind(row) == ident), '物件元件')

    def linked(k):
        return [row for row in _rows(root, k) if 1077936128 < _kind(row) < 1082130432 and _ref(row) == ident]
    preview = s._one(linked(8), '关联的元件预览')
    instances = linked(5)
    item = _id(pref.children(), 2)
    s._require(item in w._prefabs() and pref == _definition(preview), '定义和预览组件不一致或版本不支持')
    scene = s._get_tab(tabs, 3)
    assets = s._get_tab(tabs, 6)
    required = [(assets, 100, ident), (scene, 100, ident), (scene, 400, _kind(preview))]
    required.extend(((scene, 200, _kind(row)) for row in instances))
    s._require(len({ident, _kind(preview), *map(_kind, instances)}) == len(instances) + 2, '元件或实例标识重复')
    for tab, group, key in required:
        s._require(tab.members.count(_member(group, key)) == 1, '元件库或场景登记缺失')
    s._require(all((_id(row.children(), 8) == item for row in instances)), '实例模型不同')
    return (preview, instances)


def _read(root, tabs, ident):
    preview, linked = _bindings(root, tabs, ident)
    return dict(id=ident, name=_title(preview), previewId=_kind(preview), modelId=_id(preview.children(), 8), instanceIds=list(map(_kind, linked)), runtimeVerified=False)


def inspect(data):
    if graph._mode(data) != 'beyond':
        return []
    root = g.parse_fields(s._payload(data))
    if not g._all(root, 4):
        return []
    result = []
    for row in _rows(root, 4):
        key = g._first(row.children(), 1)
        if key and key.value and (1077936128 < key.value < 1082130432):
            try:
                result.append(_read(root, s._tabs(data), key.value))
            except (KeyError, TypeError, ValueError, IndexError):
                result.append(dict(id=key.value, unsupportedShape=True, runtimeVerified=False))
    return result


def _create(root, tabs, data, op, key):
    pid = _object_id(op['previewId'])
    s._require(pid != key and g.write_varint(pid) not in data, '预览编号已占用')
    src = _object_id(op['source'])
    entity = s._one((q for q in w.eg.read_entity_records_blob(data) if q.entity_id == src), '源物件')
    s._require(w._is_object(entity) and (not w._static_flag(entity)), '需要本关空白动态物件')
    s._require(s._get_tab(tabs, 3).members.count(_member(200, src)) == 1, '未找到场景物件登记')
    row = s._one((r for r in _rows(root, 5) if _kind(r) == src), '源记录')
    parts = g.parse_fields(w.donor._rewrite_name(row.data, _name(op['name'])))
    s._require(all((f.number in (1, 2, 5, 6, 7, 8) for f in parts)), '有未识别的附加字段')
    s._require([_kind(c) for c in g._all(parts, 5)] == [1, 13, 14, 38, 40, 111, 61, 62, 19, 52] and all((not f.children()[1].data for f in g._all(parts, 5) if _kind(f) in (19, 52))), '未核实的元件元数据或存在覆盖')
    preview = _m(1, _v(1, pid), _m(2, _v(1, key)), *(p for p in parts if p.number not in (1, 2)))
    root = _add(_add(root, 4, _definition(preview)), 8, preview)
    root = _register(root, tabs, 6, (100, key))
    return _register(root, tabs, 3, (400, pid), (100, key))


def _deploy(root, tabs, op, key):
    src = _object_id(op['source'])
    preview, _ = _bindings(root, tabs, src)
    s._require(sum((1077936128 < _kind(r) < 1082130432 for r in _rows(root, 5))) < 3000, '场景物件数量超限')
    fields = preview.children()
    body = g.encode_fields([_v(1, key), *fields[1:]])
    for name, field in [('position', 1), ('rotation', 2), ('scale', 3)]:
        if name not in op:
            continue
        x = op[name]
        if name == 'scale' and type(x) in (int, float):
            x = [x] * 3
        xyz = w._vec(x, name)
        if name == 'scale':
            s._require(0 < min(xyz) and max(xyz) <= 50, '缩放超限')
        body = w.vectors.rewrite_record(body, field, xyz)
    return _register(_add(root, 5, g.Field(1, 2, data=body)), tabs, 3, (200, key))


def _rename(root, tabs, op, key):
    preview, actors = _bindings(root, tabs, key)
    name = _name(op['name'])
    before = _title(preview)
    s._require(name != before, '新旧名称相同')
    renamed = replace(preview, data=w.donor._rewrite_name(preview.data, name))
    for k in (4, 5, 8):
        rows = s._field(root, k).children()
        for i, row in enumerate(rows):
            if k == 4 and row.number == 1 and (_kind(row) == key):
                rows[i] = _definition(renamed)
            if k == 8 and row == preview:
                rows[i] = renamed
            if k == 5 and row in actors and (_title(row) == before):
                rows[i] = replace(row, data=w.donor._rewrite_name(row.data, name))
        root = _table(root, k, rows)
    return root


def apply(data, op):
    action = op.get('op')
    s._require(action in OPS, '未知元件操作')
    graph._keys(op, ('op', *OPS[action]['required']), OPS[action]['optional'])
    root = g.parse_fields(s._payload(data))
    s._require(not g._all(root, 42) and s._field(root, 43).data.startswith(b'7.2.'), '仅支持 7.2 超限元件')
    tabs = s._tabs(data)
    key = _object_id(op['id'])
    if action != RENAME:
        s._require(g.write_varint(key) not in data, '元件或布设标识已占用')
    if action == OBJECT:
        root = _create(root, tabs, data, op, key)
    elif action == DEPLOY:
        root = _deploy(root, tabs, op, key)
    else:
        root = _rename(root, tabs, op, key)
    result = s._wrap(g.encode_fields(root))
    detail = _read(g.parse_fields(s._payload(result)), s._tabs(result), op['source'] if action == DEPLOY else key)
    if action == DEPLOY:
        inst = s._one((r for r in w.eg.read_entity_records_blob(result) if r.entity_id == key), '新布设实例')
        s._require(key in detail['instanceIds'] and list(inst.transform.position.triple()) == s._vector(op['position'], 'position'), '布设位置回读失败')
    else:
        s._require(detail['name'] == op['name'], '物件元件名称回读失败')
    return (result, detail)
