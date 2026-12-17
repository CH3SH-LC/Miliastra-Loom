"""Create new records from compatible prototypes in the active level copy."""
from __future__ import annotations

import json
from pathlib import Path

import combat
import combat_vehicle as vehicle
import engine
import gil_container as gil
import graph_ops as graph
import higher
import library_ops as lib
import system_ops as system
import world_codec as codec
import world_ops as objects
from graph_ops import _m, _v, _text
from system_ops import _field, _one, _require as need


def operations():
    names = {"combat.vehicleBoost", "combat.localProjectile", "world.actor",
             "world.assets", "world.whiteboxPlace"}
    rows = json.loads((Path(__file__).resolve().parents[2] / "catalog" / "actions.json").read_bytes())
    result = {}
    for row in rows:
        key = row["action"]
        if key in names:
            spec = row["schema"]
            result[key] = dict(description=row["purpose"], schema=spec, required=spec["required"],
                               optional=sorted(set(spec["properties"]) - set(spec["required"])))
    need(set(result) == names, "动作目录不完整")
    return result


OPS = operations()


def actor(data, p, entities):
    need(p["confirmMapping"] is True, "请先在编辑器中核实体型、动作名和动作值的对应关系")
    need(p["once"] == ("seconds" in p), "仅单次播放需要 seconds")
    host = objects._object(entities, p["host"])
    need(host.tag == p["expectedTemplate"] and not objects._static_flag(host),
         "需要模板编号一致、未挂图的标准动态物件")
    need(p["actionName"].strip(), "动作名不能为空")
    event, node = codec.expr_event, codec.step_node
    actions = [node(66, event(), p["state"], p["actionValue"])]
    steps = []
    if p["once"]:
        need(p["actionValue"] != 0 and p["graphId"] + 1 < (257 << 22), "单次播放需要非初始动作和相邻空闲图号")
        label = "动作" + str(p["graphId"])
        actions.append(node(79, event(), label, False, {"list": [p["seconds"]]}, event(1)))
        branch = {"if": node(14, event(2), {"type": "string", "value": label}),
                  "then": [node(66, event(), p["state"], 0)]}
        steps.append(codec.when(p, "动作结束归位", [branch], 83, 1))
    steps.insert(0, codec.when(p, "播放" + p["actionName"], actions))
    result = codec.apply_steps(data, steps)
    ids = [s["graphId"] for s in steps]
    updated = _one((e for e in engine._read(result)[1] if e.entity_id == p["host"]), "动态宿主")
    need(sorted(engine._mounts(updated)) == sorted(ids), "动作图挂载读回不符")
    return result, dict(host=p["host"], graphIds=ids, body=p["body"], actionName=p["actionName"],
                        actionValue=p["actionValue"], mappingSource="caller", appearanceVerified=False)


def assets(data, p, entities):
    ids = p["ids"]
    need(len(set(ids)) == len(ids), "静态物件选择重复")
    new_ids = []
    for i, ident in enumerate(ids):
        source = objects._object(entities, ident)
        need(objects._static_flag(source), "只支持独立、未挂图的静态物件")
        position = [v + d for v, d in zip(source.transform.position.triple(), p["offset"])]
        new_id = p["startId"] + i
        data, _ = objects.apply(data, dict(op="entity.place", prototype=ident, id=new_id,
                                          template=source.tag, position=position, registerInSourceTab=True))
        new_ids.append(new_id)
    placed = {e.entity_id: e for e in engine._read(data)[1]}
    for old, new in zip(ids, new_ids):
        src, dst = entities[old], placed[new]
        need(src.tag == dst.tag and objects._static_flag(dst) and
             src.transform.rotation.triple() == dst.transform.rotation.triple() and
             src.transform.scale.triple() == dst.transform.scale.triple(), "静态物件布局回读不符")
    return data, dict(sourceIds=ids, createdIds=new_ids)


def whitebox(data, p, entities):
    src = entities.get(p["prototype"])
    # The cuboid model belongs to the whitebox family and is outside the
    # ordinary scenery template range. Preserve its own component payloads.
    need(src is not None and src.tag == 10009001 and src.ref == {1: src.tag, 2: 1}
         and src.transform is not None and not objects._static_flag(src),
         "请选择本关未挂图的标准动态白盒长方体原型")
    uid = p["id"]
    need(uid >> 22 == 257 and uid & 65535 and gil.write_varint(uid) not in data, "新物件编号无效或已占用")
    need(sum(1 for k in entities if k >> 22 == 257) < 3000, "物件数量超过上限")
    position, rotation, size = [objects._vec(p[k], k) for k in ("position", "rotation", "size")]
    body = objects.donor.clone_record(src, uid, position, objects._name(p["name"]))
    for key, value in ((objects.vectors.ROTATION_FIELD, rotation), (objects.vectors.SCALE_FIELD, size)):
        body = objects.vectors.rewrite_record(body, key, value)
    roots = gil.parse_fields(system._payload(data))
    updated = lib._add(roots, 5, gil.Field(1, gil.WIRE_LENGTH, data=body))
    result, tab = objects._register_in_source_tab(system._wrap(gil.encode_fields(updated)), src.entity_id, [uid])
    row = _one((e for e in engine._read(result)[1] if e.entity_id == uid), "新增白盒")
    need(row.tag == src.tag and row.ref == src.ref and row.signature == src.signature
         and objects.donor.read_name(row) == p["name"] and not objects._static_flag(row)
         and row.transform.position.triple() == position and row.transform.rotation.triple() == rotation
         and row.transform.scale.triple() == size, "白盒几何或组件读回不符")
    return result, dict(id=uid, template=src.tag, prototype=src.entity_id, tab=tab)


def member(tabs, tab, group, uid):
    need(system._get_tab(tabs, tab).members.count(system.directory.Member(group, uid)) == 1,
         "操控图或投射物没有在对应页签唯一登记")


def header_for(record, gid):
    head = _field(record.raw, 1)
    need(_field(head.children(), 5, 0).value == record.graph_id, "原图号不匹配")
    return _m(1, *(_v(5, gid) if x.number == 5 else x for x in head.children()))


def vehicle_source(table, tabs, p):
    choices = []
    for row in table.records:
        if row.header.get(2) != 20010 or ("sourceGraphId" in p and row.graph_id != p["sourceGraphId"]):
            continue
        if row.nodes and all(graph.dv.num(_field(n.fields, k).children(), 2) == combat.SKILL
                             for n in row.nodes for k in (2, 3)):
            choices.append(row)
    need(choices, "本关缺少符合条件的操控图。外层图种应为 20010，节点所属图种应为 20002")
    need(len({header_for(row, p["graphId"]).data for row in choices}) == 1,
         "有多种操控图头，请用 sourceGraphId 明确选择")
    source = choices[0]
    member(tabs, 67, 7400, source.graph_id)
    return source


def boost(data, p, source):
    gid = p["graphId"]
    step = combat.recipe("vehicleBoost", p, gid, p.get("name", "操控加速"))
    trial, _ = combat.client_graph(data, step)
    body = [header_for(source, gid) if f.number == 1 else f for f in graph._record(trial, gid).raw]
    result = graph._compiler()._insert_graph_record(data, _m(1, _m(1, *body)))
    need(list(graph._record(result, gid).raw) == body, "操控图头或节点读回不符")
    result, tab = combat.register(result, gid, 20010)
    return result, dict(tab=tab, nodeGraphKind=combat.SKILL)


def projectile_record(rows, p):
    src = _one((r for r in rows if lib._kind(r) == p["sourceProjectileId"]), "本关投射物原型")
    need(lib._id(src.children(), 2) == 10003001, "需要本地投射物原型")
    pid = p["projectileId"]
    name = p.get("projectileName", "投射物" + str(pid))
    names = {v.data.decode() for r in rows for c in gil._all(r.children(), 6) if lib._kind(c) == 1
             for b in gil._all(c.children(), 11) for v in gil._all(b.children(), 1)}
    need(name.strip() and name not in names, "投射物名称为空或已存在")
    movement = [(8, 11), 21, 1]
    need(vehicle.fetch(src, movement + [1]).value == 2, "只支持抛物线运动")
    path = movement + [12, 1]
    original = vehicle.fetch(src, path).children()
    need(len({v.number for v in original}) == len(original) and
         all(v.number in (1, 2, 3) and v.wire_type == 5 for v in original), "未知速度结构")
    velocity = [graph._number(v) for v in p["velocity"]]
    need(any(velocity), "速度向量不能全为零")
    vector = _m(1, *(vehicle.floating(i, v) for i, v in enumerate(velocity, 1) if v))
    out = vehicle.assign(src, [1], _v(1, pid))
    out = vehicle.assign(out, [(6, 1), 11, 1], _text(1, name))
    out = vehicle.assign(out, path, vector)
    need(vehicle.fetch(out, path) == vector and lib._kind(out) == pid and
         vehicle.fetch(out, [(6, 1), 11, 1]).data.decode() == name, "投射物信息回读不符")
    return out, dict(projectileId=pid, projectileName=name, velocity=velocity)


def launch_values(record):
    need([n.definition_id for n in record.nodes] == [200042, 200052, 200030, 200031, 200033],
         "仅支持开始、发射及三个辅助节点组成的标准操控发射图")
    values = list(graph.edges.parse_values(record.nodes[1]))
    need(len(values) == 2 and {v.port_index for v in values} == {0, 4}, "发射节点常量布局不匹配")
    return {v.port_index: v.value for v in values}


def shot(data, p, source):
    gid, pid = p["graphId"], p["projectileId"]
    tabs = system._tabs(data)
    member(tabs, 17, 2500, p["sourceProjectileId"])
    roots = gil.parse_fields(system._payload(data))
    factions = _field(_field(roots, 11).children(), 2).children()
    need(any(lib._id(row.children(), 2) == p["factionId"] for row in gil._all(factions, 1)),
         "目标阵营未登记")
    need(gil.write_varint(pid) not in data, "新投射物编号已出现")
    projectile, details = projectile_record(lib._rows(roots, 4), p)
    old = launch_values(source)
    need(old[0] == p["sourceProjectileId"], "原发射图没有引用指定投射物")
    new = {0: pid, 4: p["factionId"]}

    def edit(pin):
        if pin.number != 4 or graph._pin_key(pin) not in ((3, 0), (3, 4)):
            return pin
        index = graph._pin_key(pin)[1]
        path = [3, 101, 1]
        need(vehicle.fetch(pin, path).value == old[index], "发射参数位置与原值不符")
        return vehicle.assign(pin, path, _v(1, new[index]))

    launch = _m(3, *source.nodes[1].fields)
    need(source.raw.count(launch) == 1, "原发射节点不唯一")
    title = _field(source.raw, 2)
    body = [header_for(source, gid) if f.number == 1 else
            _text(2, p.get("name", "操控发射")) if f == title else
            _m(3, *(edit(x) for x in f.children())) if f == launch else f for f in source.raw]
    roots = lib._register(lib._add(roots, 4, projectile), tabs, 17, (2500, pid))
    result = graph._compiler()._insert_graph_record(system._wrap(gil.encode_fields(roots)),
                                                   _m(1, _m(1, *body)))
    result, _ = combat.register(result, gid, 20010)
    actual = graph._record(result, gid)
    need(actual.raw == body and launch_values(actual) == new, "发射图或发射参数回读不符")
    member(system._tabs(result), 17, 2500, pid)
    need(lib._rows(gil.parse_fields(system._payload(result)), 4).count(projectile) == 1,
         "投射物回读不符")
    return result, dict(**details, factionId=new[4], sourceProjectileId=old[0])


def apply(data, op):
    key = op["op"]
    p = {k: v for k, v in op.items() if k != "op"}
    higher.validate(p, OPS[key]["schema"])
    need(graph._mode(data) == "beyond", "只支持超限关卡副本")
    before, entities, table = engine._read(data)
    handlers = {"world.actor": actor, "world.assets": assets, "world.whiteboxPlace": whitebox}
    if key in handlers:
        result, info = handlers[key](data, p, {e.entity_id: e for e in entities})
        allowed = {5, 6, 10} if key == "world.actor" else {5, 6}
        additions = len(info.get("graphIds", []))
    else:
        gid = p["graphId"]
        need(gil.write_varint(gid) not in data, "新操控图编号已出现")
        need("name" not in p or p["name"].strip(), "操控图名称不能为空")
        source = vehicle_source(table, system._tabs(data), p)
        create = boost if key == "combat.vehicleBoost" else shot
        result, info = create(data, p, source)
        allowed = {6, 10} if create == boost else {4, 6, 10}
        additions = 1
        info.update(sourceGraphId=source.graph_id, graphId=gid, graphKind=20010)
        if {"bindSkillId", "replaceGraphId", "cooldownMs"} & p.keys():
            need({"bindSkillId", "replaceGraphId"} <= p.keys(), "请同时提供 bindSkillId 和 replaceGraphId")
            result, info["binding"] = vehicle.bind(result, p)
            allowed.update((15, 16))
        member(system._tabs(result), 67, 7400, gid)
        need(graph._record(result, gid).header.get(2) == 20010, "操控图种不符")
    after, _, graphs = engine._read(result)
    engine._check_mount_budget(after)
    known = {r.graph_id: r.raw for r in graphs.records}
    need(len(known) == len(table.records) + additions and
         all(known.get(r.graph_id) == r.raw for r in table.records), "原图有变化或新增图数量不符")
    changed = set(engine._field_changes(before, after))
    need(changed and changed <= allowed and after.level_id == before.level_id, "出现计划外字段变化")
    return result, dict(**info, runtimeVerified=False)
