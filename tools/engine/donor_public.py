"""Create assets from verified records inside the supplied level copy only."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import math
import struct

import creature_ops as creatures
import entity_geometry as geometry
import equipment_ops as gear
import gil_container as g
import inventory_ops as inventory
import library_ops as lib
import npc_ops as npc
import option_ops as options
import path_ops as paths
import variable_ops
import shop_ops as shop
import skill_ops as skills
import system_ops as s
from npc_ops import _m, _num, _v
from system_ops import _field, _one, _require


def _spec(text, required, optional=""):
    return dict(description=text, required=required.split(), optional=optional.split())


OPS = {
    "patrol.deploy": _spec(
        "从本关交战型复杂造物复制元件、预览、场景造物和独立双点路径。沿用原型的决策图和状态图，场景事件独立配置。",
        "source prefab preview id name pathId position points"),
    "patrol.visit": _spec(
        "从本关访客原型复制友方造物及独立双点路径。沿用已登记的决策图、状态图和关卡变量，场景交互独立配置。",
        "source prefab preview id name pathId position points"),
    "world.patrol": _spec(
        "以本关巡逻原型建立双点巡逻造物，首点为出生点，两端相向。沿用原型的交战配置。",
        "source prefab preview id name pathId fromPoint toPoint"),
    "template.material": _spec(
        "复制本关默认材料，登记道具页签。sourceId 从 inspect 的 prototypes.materials 选择。",
        "sourceId id name"),
    "template.valuedItem": _spec(
        "从本关默认材料创建含单价的道具。currency 取本关货币编号，price 为 1–9999。交易需另配。",
        "sourceId id name currency price"),
    "equipment.loadout": _spec(
        "以本关默认材料为原型，给已有背包的默认角色安装一格装备栏。items 填 1–4 个含 id、name 的对象。",
        "sourceId typeId typeName bagId slot items"),
    "equipment.drop": _spec(
        "复制本关已登记的单堆掉落物。source 填 prototypes.pickups 的 preview 编号。"
        "prefab、preview、id 分别为新元件、预览和场景物件编号。itemId 引用本关道具。",
        "source prefab preview id name itemId count position"),
    "creature.place": _spec(
        "从本关预览建立同种水灵或火灵的独立预览。source 与 template 取 prototypes.creatures 同一项的 id 和 template。"
        "保留阵营和技能。quiet=true 将默认感知调至近零。部署到场景另用 creature.deploy。",
        "source template id name position", "yaw quiet"),
    "creature.deploy": _spec(
        "从本关已登记的水灵或火灵预览部署场景造物，保留阵营和技能。source 取预览编号。",
        "source id position", "yaw"),
    "creature.converse": _spec(
        "为本关已部署并明确属于玩家阵营的水灵、火灵或受支持的访客添加 1–4 个中文选项。事件 307 需在同一造物另行挂接。",
        "entityId labels"),
    "skill.createBlank": _spec(
        "从本关的默认空技能建立新技能，登记配对记录和技能页签。sourceId 取 prototypes.blankSkills。动作和职业绑定需另配。",
        "sourceId id name"),
}

# Fingerprints identify the default configuration only. No asset records are embedded.
_MATERIAL = "a700683da0dd4e0b54f0f0a0744321d71d08d60f1ee00c65ff50165c8822ba7d"
_BLANK = {
    "21": "e59601f018fd9e0c2944174a38969bb41361649e82fbe7f65dbb3392baeadda2",
    "35": skills.EMPTY_TRACKS_SHA256,
    "36": "30786e70e2d25cba382cd82ac3aa6e1bfe6ba55545bdef188c63df85e722c723",
}


def _name(value, units=24):
    _require(type(value) is str and value.strip() and value.isprintable() and
             len(value.encode("utf-16-le")) <= units * 2,
             f"名称须为可见文本，最长 {units} 个 UTF-16 单元")
    return value


def _text(n, value):
    return g.Field(n, g.WIRE_LENGTH, data=value.encode("utf8"))


def _free(data, *ids):
    _require(len(set(ids)) == len(ids) and all(g.write_varint(i) not in data for i in ids),
             "新编号重复、已使用或与副本中现有引用冲突，请换用空闲编号")


def _member(tabs, tab_id, group, key):
    tab = s._get_tab(tabs, tab_id)
    item = s.directory.Member(group, key)
    _require(tab.members.count(item) == 1 and sum(t.members.count(item) for t in tabs) == 1,
             f"编号 {key} 缺少唯一有效页签登记")


def _material(row, tabs):
    _require(row.id_type == 8 and row.kind == 9 and row.component_kinds == (1, 39),
             "需要本关未定价的默认材料")
    block = _one((p for p in g._all(row.fields, 4) if lib._kind(p) == 39), "材料组件")
    _require(sha256(block.data).hexdigest() == _MATERIAL, "材料配置已改变，请提供未修改的默认材料")
    _member(tabs, 19, 3100, row.template_id)
    return gear._body(row, 39, 49)


def _blank(item):
    return (item.get("tabId") == 12 and item.get("matchingPair") and
            item.get("componentKinds") == [1, 21, 35, 36] and
            all(item["componentHashes"][k] == value for k, value in _BLANK.items()))


def _skill(data, op):
    source = gear._id(op["sourceId"], 6)
    target = gear._id(op["id"], 6)
    _free(data, target)
    _one((it for it in skills.inspect(data) if it["id"] == source and _blank(it)), "本关默认空技能")
    name = _name(op["name"], 20)
    result, item = skills.apply(data, dict(op="skill.clone", sourceId=source, id=target, name=name))
    _require(_blank(item) and item["name"] == name and item["id"] == target, "空技能读回不符")
    return result, item


def _directory(data, tab_id, group, key):
    tabs = s._tabs(data)
    rows = _field(gear._root(data), 6).children()
    if not any(t.entry_id == tab_id for t in tabs):
        _require(tab_id in (25, 27), "必要页签缺失")
        rows.append(s.directory.build_directory_entry(tab_id, "未分类页签", members=((group, key),)))
    else:
        tab = s._get_tab(tabs, tab_id)
        _require(tab.owner == "root" and tab.type_code == 2 and all(m.group == group for m in tab.members),
                 "不兼容的资产页签")
        rows[tab.index] = s._tab_body(tab, [*_field(tab.raw, 3).children(), _m(5, _v(1, group), _v(2, key))])
    out, after = s._tab_write(data, tabs, rows)
    _require(s._get_tab(after, tab_id).members.count(s.directory.Member(group, key)) == 1,
             "资产登记读回不符")
    return out


def _template(data, key, name, body, kind=8):
    category, component, tag, tab, group = {
        8: (9, 39, 49, 19, 3100),
        12: (14, 44, 52, 25, 3500),
        19: (13, 46, 56, 27, 3900),
    }[kind]
    gear._id(key, kind)
    _free(data, key)
    _require(not any(t.id_type == kind and t.name == name for t in s.templates.read_templates(data)),
             "同类资产名称已使用")
    block = _m(4, _v(1, component), _m(tag, _m(1, *body)))
    entry = s.templates.build_entry(key, kind=category, name=name, blocks=(block,))
    out = s.templates.add_template(data, key, entry=entry).blob
    out = _directory(out, tab, group, key)
    _require(gear._read_template(out, key).entry_bytes == entry, "配置内容读回不符")
    return out


def _item(data, op):
    source = s._template(data, gear._id(op["sourceId"], 8))
    body = _material(source, s._tabs(data))
    key, name = gear._id(op["id"], 8), _name(op["name"], 32)
    info = dict(id=key, name=name, tabId=19, group=3100)
    if op["op"] == "template.valuedItem":
        currency = gear._id(op["currency"], 10)
        shop._check_coin(data, currency)
        price = s._uint(op["price"], "单价")
        _require(price <= 9999, "单价不得超过 9999")
        base = _field(body, 1)
        parts = base.children()
        _require(not g._all(parts, 2) and _num(parts, 4) == 4200, "材料已定价")
        parts.insert(1, shop._amount(2, currency, price))
        parts[parts.index(_v(4, 4200))] = _v(4, 4201)
        body[body.index(base)] = _m(1, *parts)
        info.update(currency=currency, price=price)
    out = _template(data, key, name, body)
    if "price" in info:
        row = _one((r for r in inventory.inspect(out)["valuedItems"] if r["id"] == key), "定价道具")
        _require(all(info[k] == v for k, v in row.items()), "道具单价读回不符")
    else:
        _material(s._template(out, key), s._tabs(out))
    _require(s._template(out, source.template_id).entry_bytes == source.entry_bytes, "原型被修改")
    return out, info


def _loadout(data, op):
    body = _material(s._template(data, gear._id(op["sourceId"], 8)), s._tabs(data))
    type_id, bag = gear._id(op["typeId"], 12), gear._id(op["bagId"], 19)
    kind, slot = _name(op["typeName"]), _name(op["slot"])
    items = op["items"]
    _require(type(items) is list and 1 <= len(items) <= 4 and
             all(type(v) is dict and set(v) == {"id", "name"} for v in items),
             "需要 1–4 个包含 id、name 的装备项")
    _require(not any(t.id_type == 19 for t in s.templates.read_templates(data)), "已有装备栏，拒绝覆盖")
    data = _template(data, type_id, kind, [_text(1, kind)], 12)
    cell = _m(1, _v(3, 90001), shop._ref(4, type_id), _text(5, slot))
    data = _template(data, bag, slot, [_m(2, cell)], 19)

    # Restrict each item to one unit and preserve only compatible interaction settings.
    base = gear._child(body, 1)
    _require(_num(base, 5) == 4301 and _num(base, 1) == 9999, "材料堆叠结构不匹配")
    base = [replace(p, value={1: 1, 5: 4300}[p.number]) if p.number in (1, 5) else p for p in base]
    interaction = [p for p in gear._child(body, 3) if p.number not in (2, 3, 4)]
    parts = [_m(1, *base), _field(body, 2), _m(3, *interaction), _field(body, 4, 0),
             _v(5, 1), _m(11, _v(1, 1), _v(2, 1), shop._ref(3, type_id))]
    for item in items:
        data = _template(data, item["id"], _name(item["name"]), parts)

    root = gear._root(data)
    for table, group in ((4, 8), (5, 7)):
        rows, row, fields = npc._avatar(root, table)
        gear._component(fields, group, 33)
        wrappers = g._all(fields, group)
        _require(all(lib._kind(w) != 34 for w in wrappers), "默认角色已有装备栏")
        fields.insert(fields.index(wrappers[-1]) + 1, _m(group, _v(1, 34), _v(2, 1), _m(45, shop._ref(1, bag))))
        rows[rows.index(row)] = _m(1, *fields)
        root = lib._table(root, table, rows)
    result = s._wrap(g.encode_fields(root))
    report = gear.inspect(result)
    _require(all(report[k] == op[k] for k in ("items", "typeId", "slot", "bagId")), "装备读回不符")
    return result, report


def _record(root, table, key):
    return _one((row for row in lib._rows(root, table) if lib._kind(row) == key), f"表 {table} 的记录 {key}")


def _drop_definition(row):
    fields = lib._definition(row).children()
    fields.insert(-1, _v(9, 2))
    return _m(1, *fields)


def _pickup(root, rows, source):
    report = _one((r for r in rows if r["preview"] == source), "本关已登记的单堆掉落物预览")
    preview = _record(root, 8, source)
    fields = preview.children()
    prefab = report["prefab"]
    _require(fields[:2] == [_v(1, source), _m(2, _v(1, prefab))] and
             [lib._kind(p) for p in g._all(fields, 7)] == [3, 6, 14, 1, 19, 18, 36] and
             _drop_definition(preview) == _record(root, 4, prefab), "掉落物预览与原型结构不匹配")
    _require(all(preview.data.count(g.write_varint(k)) == 1 for k in (source, prefab)) and
             g.write_varint(report["id"]) not in preview.data, "预览含有额外实例引用")
    settings = gear._child(gear._component(fields, 7, 36).children(), 47)
    _require(_field(settings, 7) == _m(7, _m(1, shop._ref(1, report["itemId"]), _v(2, report["count"]))),
             "只支持单种道具和确定数量的掉落物")
    return preview


def _drop(data, op):
    root = gear._root(data)
    source = lib._object_id(op["source"])
    before = gear._drops(data)
    donor = _pickup(root, before, source)
    prefab, preview, key = (lib._object_id(op[k]) for k in ("prefab", "preview", "id"))
    _free(data, prefab, preview, key)
    item = gear._id(op["itemId"], 8)
    tabs = s._tabs(data)
    _member(tabs, 19, 3100, item)
    item_data = gear._body(gear._read_template(data, item), 39, 49)
    count = s._uint(op["count"], "掉落数量")
    _require(count <= _num(gear._child(item_data, 1), 1), "掉落数量超过单堆上限")
    position = s._vector(op["position"], "position")
    fields = g.parse_fields(lib.w.donor._rewrite_name(donor.data, _name(op["name"])))
    fields[:2] = [_v(1, preview), _m(2, _v(1, prefab))]
    old = gear._component(fields, 7, 36)
    settings = gear._child(old.children(), 47)
    settings[settings.index(_field(settings, 7))] = _m(7, _m(1, shop._ref(1, item), _v(2, count)))
    fields[fields.index(old)] = replace(old, data=s._edit(old.children(), 47, g.encode_fields(settings)))
    editor = _m(1, *fields)
    placed = lib.w.vectors.rewrite_record(g.encode_fields([_v(1, key), *fields[1:]]), 1, tuple(position))
    root = lib._add(root, 4, _drop_definition(editor))
    root = lib._add(root, 8, editor)
    root = lib._add(root, 5, g.Field(1, 2, data=placed))
    root = lib._register(root, tabs, 3, (400, preview), (200, key), (3300, prefab))
    out = _directory(s._wrap(g.encode_fields(root)), 21, 3300, prefab)
    readback = gear._drops(out)
    report = _one((r for r in readback if r["prefab"] == prefab), "新增掉落物")
    _require(readback == [*before, report] and all(report[k] == op[k] for k in report), "掉落内容读回不符")
    after = gear._root(out)
    _require(_record(after, 8, source) == donor and _pickup(after, readback, preview) == editor,
             "掉落物原型或预览发生意外变化")
    transform = creatures._value(_record(after, 5, key).children(), 6, 1, 11)
    _require(s._read_vec(_field(transform, 1).data) == position, "场景掉落物位置不符")
    return out, dict(report, position=position)


def _actor(row, tabs):
    info = creatures._attributes(row)
    key, tag = gear._id(info["id"], 2), info["template"]
    _member(tabs, 3, 400, key)
    fields = row.children()
    _require(tag in creatures._MODELS and info["model"] == creatures._MODELS[tag] and
             info["sourceTemplate"] == tag and _num(_field(fields, 2).children(), 2) == 1 and
             info["nativeSkills"] == [300], "仅支持默认水灵或火灵预览")
    _require([lib._kind(p) for p in g._all(fields, 7)] == [18, 1, 3, 6, 14, 26] and
             row.data.count(g.write_varint(key)) == 1, "请使用未附加其他组件或自身引用的造物预览")
    return info


def _sensor(settings):
    # Only the two perception distances change. Preserve all other options.
    sensor = _field(settings, 1)
    values = sensor.children()
    for n, default in ((2, 8.0), (5, 12.0)):
        old = _field(values, n, g.WIRE_32BIT)
        _require(s.settings.float32(old.value) == default, "quiet 需要默认感知配置")
        values[values.index(old)] = replace(old, value=struct.unpack("<I", struct.pack("<f", 0.01))[0])
    return g.parse_fields(s._edit(settings, 1, g.encode_fields(values)))


def _creature(data, op):
    root, tabs = gear._root(data), s._tabs(data)
    source, key = gear._id(op["source"], 2), gear._id(op["id"], 2)
    _free(data, key)
    donor = _record(root, 8, source)
    info = _actor(donor, tabs)
    preview = op["op"] == "creature.place"
    table, group = (8, 400) if preview else (5, 200)
    position = s._vector(op["position"], "position")
    yaw = s._float(op.get("yaw", info["yaw"]), "yaw")
    _require(-360 <= yaw <= 360, "水平朝向须在 -360 至 360 度之间")
    fields = donor.children()
    fields[fields.index(_field(fields, 1, 0))] = _v(1, key)
    if preview:
        _require(s._uint(op["template"], "template") == info["template"], "请选用同种造物原型")
        _require(type(op.get("quiet", False)) is bool, "quiet 只能是布尔值")
        name = _name(op["name"], 20)
        fields = creatures._rewrite(fields, 5, 1, 11, lambda f: g.parse_fields(s._edit(f, 1, name.encode("utf8"))))
        if op.get("quiet"):
            fields = creatures._rewrite(fields, 5, 33, 43, _sensor)
    body = lib.w.vectors.rewrite_record(g.encode_fields(fields), 1, tuple(position))
    body = lib.w.vectors.rewrite_record(body, 2, (0.0, yaw, 0.0))
    root = lib._add(root, table, g.Field(1, 2, data=body))
    root = lib._register(root, tabs, 3, (group, key))
    out = s._wrap(g.encode_fields(root))
    reader = creatures.inspect if preview else creatures.inspect_scene
    placed = _one((r for r in reader(out) if r["id"] == key), "新增造物")
    _member(s._tabs(out), 3, group, key)
    after = gear._root(out)
    _require(placed["name"] == op.get("name", info["name"]) and placed["position"] == position and
             placed["yaw"] == yaw and placed["template"] == info["template"] and
             placed["nativeSkills"] == info["nativeSkills"] and _record(after, 8, source) == donor and
             _record(after, table, key).data == body, "造物属性、变换或原型读回不符")
    if op.get("quiet"):
        sensor = creatures._value(_record(after, table, key).children(), 5, 33, 43)
        _require(all(s.settings.float32(_field(_field(sensor, 1).children(), n, 5).value) ==
                     s._float(0.01, "感知") for n in (2, 5)), "感知读回不符")
    return out, dict(placed, table=table, group=group)


def _converse(data, op):
    key = gear._id(op["entityId"], 2)
    friendly = [r for r in creatures.inspect_scene(data) if r["id"] == key and r["faction"] == 1]
    if not friendly:
        friendly = [r for r in _routes(data, gear._root(data), s._tabs(data))
                    if r["id"] == key and r["action"] == "patrol.visit"]
    _one(friendly, "玩家阵营的已部署水灵、火灵或访客")
    _member(s._tabs(data), 3, 200, key)
    out, _ = options.copy._append_wrapper(data, key, 7, 17, options._component(op["labels"]))
    entity = _one((r for r in geometry.read_entity_records_blob(out) if r.entity_id == key), "交谈造物")
    actual = options.inspect_options(entity)
    _require(actual.get("optionLabels") == op["labels"], "造物交互选项读回不符")
    return out, dict(entityId=key, event=307, **actual)


def _graph_nodes(root, graph_id, kind):
    body = _one((gear._child(r.children(), 1) for r in lib._rows(root, 10)
                 if _num(gear._child(r.children(), 1, 1), 5) == graph_id), "造物图")
    _require(_num(gear._child(body, 1), 2) == kind, "造物图类型不符")
    return [(_num(gear._child(node.children(), 2), 5), node.children())
            for node in g._all(body, 3)]


def _variables(nodes):
    result = {}
    for definition, parts in nodes:
        if definition != 200173:
            continue
        pins = g._all(parts, 4)
        _require(len(pins) == 3 and _num(pins[1].children(), 4) == 9, "变量读取端口未知")
        name = _field(gear._child(pins[1].children(), 3, 105), 1).data.decode("utf8")
        tag = _num(pins[2].children(), 4)
        _require(tag in (5, 7) and name and name not in result, "访客变量类型或名称不符")
        result[name] = "bool" if tag == 5 else "float"
    return result


def _behavior(data, root, tabs, decision, friendly):
    _member(tabs, 58, 6600, decision)
    nodes = _graph_nodes(root, decision, 20007)
    expected = [200126, 200128, 200128, 200173 if friendly else 200150]
    _require(sorted(n for n, _ in nodes) == expected, "需要已连接的双分支决策图")
    result = dict(decisionId=decision, stateIds=[], sharedVariables=[])
    variables = _variables(nodes)
    roles = set()
    for definition, parts in nodes:
        if definition != 200128:
            continue
        pin = _one((p for p in g._all(parts, 4) if _num(p.children(), 4) == 18), "状态引用")
        state = _num(gear._child(pin.children(), 3, 101), 1)
        _member(tabs, 60, 6800, state)
        graph = _graph_nodes(root, state, 20009)
        result["stateIds"].append(state)
        ids = sorted(n for n, _ in graph)
        if ids == [200126, 200141]:
            roles.add("patrol")
        elif not friendly and ids in ([200126, 200135, 200165], [200126, 200129, 200135, 200165]):
            roles.add("combat")
        elif friendly and ids in ([200126, 200134, 200173, 200173, 200199],
                                   [200126, 200136, 200173, 200173, 200199]):
            roles.add("travel" if 200134 in ids else "turn")
            extra = _variables(graph)
            _require(not variables.keys() & extra.keys(), "访客变量用途有歧义")
            variables.update(extra)
    if friendly:
        _require(roles in ({"travel", "patrol"}, {"travel", "turn"}), "访客状态图不符")
        level = _one((e for e in geometry.read_entity_records_blob(data) if e.tag == 10003004), "关卡实体")
        settings = variable_ops.inspect_entity(level)
        for key, kind in variables.items():
            value = _one((v for v in settings if v["name"] == key), "访客关卡变量")
            _require(value["type"] == kind, "访客关卡变量类型不符")
        _require(sorted(variables.values()) == ["bool", *(["float"] * (4 if "turn" in roles else 2))],
                 "访客目标或转向变量缺失")
        result.update(sharedVariables=sorted(variables), fallback="turn" if "turn" in roles else "patrol")
    else:
        _require(roles == {"patrol", "combat"}, "巡逻或交战状态缺失")
    return result


def _route_source(data, root, tabs, route):
    refs = route.get("observedPatrolRefs", [])
    _require([x["table"] for x in refs] == [4, 8, 5] and route.get("tabId") == 36,
             "需要独立的元件、预览、场景实例和双点路径")
    prefab, preview, actor = ids = [gear._id(x["id"], 2) for x in refs]
    _require(len(set(ids)) == 3, "造物编号冲突")
    _member(tabs, 3, 400, preview)
    _member(tabs, 3, 200, actor)
    member = s.directory.Member(2700, prefab)
    _require(sorted(t.entry_id for t in tabs for m in t.members if m == member) == [3, 18],
             "复杂造物元件页签不符")
    identity = []
    for table, key in zip((4, 8, 5), ids):
        row = _record(root, table, key)
        fields = row.children()
        group = 6 if table == 4 else 5
        model = _num(fields, 2 if table == 4 else 8)
        if table != 4:
            _require(lib._ref(row) == prefab, "造物元件引用不符")
        _require(all(row.data.count(g.write_varint(old)) == int(old in (key, prefab, route["id"]))
                     for old in [*ids, route["id"]]), "造物包含附加的实例或路径引用")
        faction = creatures._value(fields, group + 1, 6, 16)
        _require(faction in ([], [_v(1, 1)]), "未知造物阵营")
        head = gear._child(creatures._value(fields, group, 80, 79), 1)
        _require(_num(head, 501) == 20007, "缺失决策图")
        path = gear._child(creatures._value(fields, group, 65, 70), 1, 2, 4)
        _require(_num(path, 1) == route["id"] and [lib._kind(p) for p in g._all(path, 2)] == [2, 3],
                 "路径或路点编号不匹配")
        _require(_num(gear._child(creatures._value(fields, group, 82, 81), 1, 1), 1) == 1,
                 "自主逻辑参数不匹配")
        mount = creatures._value(fields, group + 1, 3, 13)
        if table != 5:
            _require(not mount, "原型已挂载额外图")
        identity.append((model, bool(faction), _num(head, 2)))
    _require(len(set(identity)) == 1, "三份记录的模型、阵营或决策图不一致")
    model, friendly, decision = identity[0]
    info = _behavior(data, root, tabs, decision, friendly)
    scene = _record(root, 5, actor).children()
    position = s._read_vec(_field(creatures._value(scene, 6, 1, 11), 1).data)
    name = _field(creatures._value(scene, 5, 1, 11), 1).data.decode("utf8")
    return dict(id=actor, name=name, preview=preview, prefab=prefab, pathId=route["id"],
                model=model, position=position, points=route["points"], **info,
                action="patrol.visit" if friendly else "patrol.deploy")


def _routes(data, root, tabs):
    result = []
    for route in paths.inspect(data):
        if not route.get("observedPatrolRefs"):
            continue
        try:
            result.append(_route_source(data, root, tabs, route))
        except (ValueError, KeyError, TypeError, IndexError):
            continue
    return result


def _redirect(parts, path, old, new):
    key, *rest = path
    if not rest:
        node = _field(parts, key, 0)
        _require(node.value == old, "巡逻路径标识已改变")
        return [_v(key, new) if v is node else v for v in parts]
    nested = _redirect(_field(parts, key).children(), rest, old, new)
    return g.parse_fields(s._edit(parts, key, g.encode_fields(nested)))


def _patrol(data, op):
    root, tabs = gear._root(data), s._tabs(data)
    source = gear._id(op["source"], 2)
    wanted = "patrol.visit" if op["op"] == "patrol.visit" else "patrol.deploy"
    prior = _routes(data, root, tabs)
    donor = _one((r for r in prior if r["id"] == source and r["action"] == wanted), "本关同类巡逻原型")
    prefab, preview, actor = ids = [gear._id(op[n], 2) for n in ("prefab", "preview", "id")]
    path_id = paths._key(op["pathId"])
    _free(data, *ids, path_id)
    name = _name(op["name"], 20)
    if op["op"] == "world.patrol":
        position, end = (s._vector(op[k], k) for k in ("fromPoint", "toPoint"))
        yaw = math.degrees(math.atan2(end[0] - position[0], end[2] - position[2]))
        points = [dict(position=position, rotation=[0, yaw, 0]),
                  dict(position=end, rotation=[0, yaw - 180 if yaw > 0 else yaw + 180, 0])]
    else:
        position = s._vector(op["position"], "position")
        points = op["points"]
    points = paths._points(points)
    routed, _ = paths.apply(data, dict(op="path.create", id=path_id, name=name, points=points))
    root, tabs = gear._root(routed), s._tabs(routed)
    for table, old, new in zip((4, 8, 5), (donor["prefab"], donor["preview"], source), ids):
        group = 6 if table == 4 else 5
        fields = _record(root, table, old).children()
        fields = _redirect(fields, (1,), old, new)
        if table != 4:
            fields = _redirect(fields, (2, 1), donor["prefab"], prefab)
        fields = creatures._rewrite(fields, group, 1, 11, lambda f: g.parse_fields(s._edit(f, 1, name.encode())))
        fields = creatures._rewrite(fields, group, 65, 70,
                                     lambda f: _redirect(f, (1, 2, 4, 1), donor["pathId"], path_id))
        if table == 5:
            # Scene events and interaction labels belong to the original actor.
            fields = [p for p in fields if not (p.number == 7 and lib._kind(p) == 17)]
            fields = creatures._rewrite(fields, 6, 3, 13, lambda _: [])
            raw = lib.w.vectors.rewrite_record(g.encode_fields(fields), 1, tuple(position))
            fields = g.parse_fields(raw)
        root = lib._add(root, table, _m(1, *fields))
    root = lib._register(root, tabs, 3, (400, preview), (2700, prefab), (200, actor))
    root = lib._register(root, tabs, 18, (2700, prefab))
    result = s._wrap(g.encode_fields(root))
    after = gear._root(result)
    final = _routes(result, after, s._tabs(result))
    report = _one((r for r in final if r["id"] == actor), "新增巡逻造物")
    _require(final == [*prior, report] and report == dict(donor, id=actor, name=name, prefab=prefab,
             preview=preview, pathId=path_id, position=position, points=points), "巡逻原型或新路径读回不符")
    _require(_field(after, 10) == _field(gear._root(data), 10), "既有决策图或状态图已改变")
    return result, dict(report, sharesBehavior=True, copiedSceneEvents=False)


def inspect(data):
    """Report eligible source records. Validate each target independently on write."""
    result = dict(materials=[], blankSkills=[], creatures=[], pickups=[], patrols=[], runtimeVerified=False)
    errors = (ValueError, KeyError, IndexError, TypeError, UnicodeError)
    try:
        root, tabs = gear._root(data), s._tabs(data)
    except errors:
        return result
    for item in s.templates.read_templates(data):
        if item.id_type != 8:
            continue
        try:
            _material(item, tabs)
        except errors:
            continue
        result["materials"].append(dict(id=item.template_id, name=item.name))
    for item in skills.inspect(data):
        if _blank(item):
            result["blankSkills"].append(dict(id=item["id"], name=item["name"]))
    for section in g._all(root, 8):
        for row in g._all(section.children(), 1):
            try:
                item = _actor(row, tabs)
            except errors:
                continue
            result["creatures"].append({k: item[k] for k in ("id", "template", "name")})
    try:
        rows = gear._drops(data)
    except errors:
        rows = []
    for row in rows:
        try:
            _pickup(root, rows, row["preview"])
        except errors:
            continue
        result["pickups"].append(row)
    result["patrols"] = _routes(data, root, tabs)
    return result


_HANDLERS = {
    "patrol.deploy": _patrol,
    "patrol.visit": _patrol,
    "world.patrol": _patrol,
    "template.material": _item,
    "template.valuedItem": _item,
    "equipment.loadout": _loadout,
    "equipment.drop": _drop,
    "creature.place": _creature,
    "creature.deploy": _creature,
    "creature.converse": _converse,
    "skill.createBlank": _skill,
}


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    name = op.get("op")
    _require(name in OPS, "未知原型操作")
    spec = OPS[name]
    allowed = {"op", *spec["required"], *spec["optional"]}
    missing = set(spec["required"]) - set(op)
    _require(not missing, f"{name} 缺少参数 {sorted(missing)}")
    _require(set(op) <= allowed, f"{name} 出现未知参数 {sorted(set(op) - allowed)}")
    gear._root(data)
    out, report = _HANDLERS[name](data, op)
    _require(out != data, "操作未改变副本")
    return out, dict(report, runtimeVerified=False)
