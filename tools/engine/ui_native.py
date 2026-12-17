from __future__ import annotations
import ui_ops as u
from ui_ops import _one, _msg as m, _int as i, _string as s, _check as check
g = u.g
NAME = {'type': 'string', 'minLength': 1, 'maxLength': 32}
VEC = {'type': 'array', 'items': {'type': 'number', 'minimum': -8192, 'maximum': 8192}, 'minItems': 2, 'maxItems': 2}
LAYOUT = {'name': NAME, 'offset': VEC, 'size': {**VEC, 'items': {**VEC['items'], 'minimum': 1}}}


def _server_body(action, p, guid):
    empty = i(501, 18446744073709551615)
    if action == 'ui.timer':
        tag, kind, code = (21, 11, 27)
        value = m(21, s(503, p['timer']))
    elif action == 'ui.board':
        tag, kind, code = (22, 12, 28)
        cells = []
        for slot in range(8):
            slot_field = [i(501, slot)] if slot else []
            link = m(502, *slot_field, s(502, p['variable'])) if slot < 4 else m(502, empty)
            cells.append(m(510, *slot_field, link))
        value = m(22, *(i(key, 1) for key in (501, 502, 505, 506, 507, 508, 509)), *cells, *(m(511, i(501, n), m(502, empty)) for n in range(1, 7)))
    else:
        check(action == 'ui.itemDisplay', '不支持的控件')
        tag, kind, code = (28, 18, 35)
        value = m(28, *(i(n, 1) for n in range(501, 505)), m(505, empty), i(506, 2), *(m(n, empty) for n in (507, 510, 511, 514, 515, 516)), i(517, 2))
    return m(505, m(tag), i(501, kind), i(502, code), m(503, value, i(501, kind + 1), i(502, code), i(503, 1), m(504, i(2, 1), i(3, 8), i(4, guid))))


def _replace(section, guid, node):
    item = u._unique([f for f in g._all(section, 502) if u._num(f.children(), 501) == guid], '控件')
    return u._sub(section, item, node)


def _server(action, p, section, nodes):
    spec = {'op': 'ui.progress.create', **{k: p[k] for k in (*LAYOUT, 'parentGuid') if k in p}}
    changed, guid = u._create(section, nodes, spec)
    row = u._unique([x for x in g._all(changed, 502) if u._num(x.children(), 501) == guid], '新控件')
    parts = row.children()
    old = u._unique(u._component(parts, 20), '新控件外壳')
    value = _server_body(action, p, guid)
    return (_replace(changed, guid, m(502, *u._sub(parts, old, value))), guid, {guid})


def apply(action, p, src):
    root, section, nodes = u._tree(src)
    check(nodes and (not g._all(root, 42)), '需要超限控件树')
    baseline = set(nodes)
    server = action in {'ui.timer', 'ui.board', 'ui.itemDisplay'}
    changed, guid, added = _server(action, p, section, dict(nodes))
    result = g.encode_container(g.Container(g.SUBTYPE_LEVEL, g.encode_fields(u._sub(root, _one(root, 9), m(9, *changed)))))
    after = u._tree(result)[2]
    check(set(after) == baseline | added and (not baseline & added), '控件表未按预期变化')
    ctrl = after[guid]
    view = u._summary(ctrl)
    check(ctrl.name == p['name'], '名称读回不匹配')
    check(set(view['rects']) == set(u._PLATFORMS), '布局未覆盖四平台')
    for key in ('offset', 'size'):
        check(all((r[key] == u._vector(key, p[key]) for r in view['rects'].values())), '四端布局读回不符')
    view['type'] = action
    if server:
        check(_server_body(action, p, guid) in ctrl.wrapper.children(), '控件数据未保留')
        view.update({k: p[k] for k in ('timer', 'variable') if k in p})
    return (result, view)
