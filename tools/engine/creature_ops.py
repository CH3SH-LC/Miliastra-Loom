from __future__ import annotations
from contracts import load, pairs
import gil_container as g
import system_ops as sysops
from system_ops import _field, _one, _require, _vector, _float, _wrap, _payload, _read_vec
from ui_ops import _msg, _int, _string, _sub
_MODELS = {30002006: 10002006, 30002007: 10002007}


def _numeric(fields, n):
    return _field(fields, n, g.WIRE_VARINT).value


def _wraps(fields, section, kind):
    return [f for f in g._all(fields, section) if _numeric(f.children(), 1) == kind]


def _value(fields, section, kind, tag):
    item = _one(_wraps(fields, section, kind), f'造物属性 {section}/{kind}')
    return _field(item.children(), tag).children()


def _rewrite(fields, section, kind, tag, change):
    before = _one(_wraps(fields, section, kind), f'造物属性 {section}/{kind}')
    block = before.children()
    old = _field(block, tag)
    after = _msg(section, *_sub(block, old, _msg(tag, *change(old.children()))))
    return _sub(fields, before, after)


def _attributes(raw):
    d = raw.children()
    key, tag = (_numeric(d, 1), _numeric(d, 8))
    ref = _field(d, 2).children()
    m = _field(_value(d, 5, 30, 40), 1).children()
    name = _field(_value(d, 5, 1, 11), 1).data.decode('utf8')
    transform = _value(d, 6, 1, 11)
    skills = _field(_value(d, 5, 47, 57), 1).children()
    blocks = [_numeric(p.children(), 1) for p in g._all(d, 5)]
    stats = _value(d, 6, 7, 17)
    return dict(id=key, name=name, template=tag, sourceTemplate=_numeric(ref, 1), model=_numeric(m, 1), position=_read_vec(_field(transform, 1).data), yaw=_read_vec(_field(transform, 2).data)[1], scale=_read_vec(_field(transform, 3).data), nativeSkills=[_numeric(k.children(), 1) for k in g._all(skills, 2)], propertyKinds=blocks, attributeCount=len(stats), runtimeVerified=False)


def inspect(data):
    root = g.parse_fields(_payload(data))
    if g._all(root, 42):
        return []
    out = []
    for section in g._all(root, 8):
        for item in g._all(section.children(), 1):
            try:
                out.append(_attributes(item))
            except (ValueError, TypeError, UnicodeError):
                continue
    return out


def inspect_scene(data):
    root = g.parse_fields(_payload(data))
    if g._all(root, 42):
        return []
    rows = [r for block in g._all(root, 5) for r in g._all(block.children(), 1)]
    candidates = []
    for row in rows:
        try:
            key = _numeric(row.children(), 1)
            if 1082130432 < key < 1086324736:
                candidates.append((key, row))
        except ValueError:
            continue
    if not candidates:
        return []
    try:
        tabs = sysops._tabs(data)
    except ValueError:
        return []
    out = []
    for key, row in candidates:
        tab_ids = [tab.entry_id for tab in tabs for m in tab.members if m.group == 200 and m.member_id == key]
        if len(tab_ids) != 1 or tab_ids[0] is None or sum((i == key for i, _ in candidates)) != 1:
            continue
        try:
            item = _attributes(row)
            ref = _field(row.children(), 2).children()
            tag = item['template']
            if tag not in _MODELS or item['sourceTemplate'] != tag or _numeric(ref, 2) != 1 or (item['model'] != _MODELS[tag]):
                continue
            faction = _value(row.children(), 6, 6, 16)
            item.update(faction=_numeric(faction, 1) if g._all(faction, 1) else None, tabId=tab_ids[0], group=200, table=5)
            out.append(item)
        except (ValueError, TypeError, UnicodeError):
            continue
    return out
