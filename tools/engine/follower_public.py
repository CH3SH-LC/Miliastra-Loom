"""Reuse a compatible full-follow component from the caller's own copy."""

from __future__ import annotations

import math

import actor_ops
import engine
import follow_ops as follower
import gil_container as gil
import graph_ops
import logic_ops
from chapters import demand

ACTION = "follower.lesson"
OPS = {
    ACTION: {
        "description": "复用本关的完整跟随组件，设置跟随偏移，在目标的创建事件图中启动。需要超限 7.2 动态物件。",
        "required": ["entityId", "targetId", "graphId", "offset"],
        "optional": ["sourceEntityId"],
    }
}


def _standard(component):
    """Reject unknown fields, IDs and binary payloads before copying a component."""
    numbers = gil.WIRE_VARINT
    message = gil.WIRE_LENGTH
    floating = gil.WIRE_32BIT

    def shape(field, signature):
        fields = field.children()
        demand(len(fields) == len(signature) and all(
            x.number in signature and x.wire_type == signature[x.number] for x in fields
        ) and len({x.number for x in fields}) == len(fields), "跟随组件字段不匹配")

    shape(component, {1: numbers, 2: numbers, 19: message})
    get = follower._child
    demand(get(component, 1).value == 9 and get(component, 2).value == 1, "组件类型不符")
    payload = get(component, 19)
    shape(payload, {2: message, 3: message, 4: message, 5: numbers, 6: numbers, 7: message, 502: message})
    demand(get(payload, 2).data == b"default" and get(payload, 502).data.decode("utf8").strip(), "需要默认挂点")
    demand(get(payload, 5).value == 1200 and get(payload, 6).value == 1100, "跟随类型不符")
    for axis in (3, 4):
        vector = get(payload, axis).children()
        demand(len(vector) == len({field.number for field in vector}) and all(
            field.number in (1, 2, 3) and field.wire_type == floating
            and math.isfinite(follower._read_float(field)) for field in vector
        ), "偏移或旋转不是有限向量")
    mode = get(payload, 7)
    shape(mode, {1: numbers, 13: message})
    demand(get(mode, 1).value == 2, "需要有效的完整跟随分支")
    params = get(mode, 13)
    shape(params, {1: floating, 2: floating, 3: floating, 4: numbers, 501: floating, 502: numbers})
    demand(all(math.isfinite(follower._read_float(get(params, n))) for n in (1, 2, 3, 501)), "跟随参数无效")
    demand(all(get(params, n).value in (0, 1) for n in (4, 502)), "跟随标志无效")


def _part(record):
    indices = follower.components.wrapper_indices(record.fields, 7, 9)
    demand(len(indices) == 1, "来源实体需要一个跟随组件")
    component = record.fields[indices[0]]
    _standard(component)
    return component


def candidates(records):
    choices = {}
    for record in records:
        try:
            choices[record.entity_id] = _part(record)
        except (ValueError, TypeError, IndexError, KeyError):
            continue
    return choices


def apply(data, op):
    spec = OPS[ACTION]
    required = set(spec["required"])
    keys = set(op) - {"op"}
    demand(required <= keys <= required | set(spec["optional"]), "跟随参数不完整或含未知字段")
    for key in keys - {"offset"}:
        demand(type(op[key]) is int and op[key] > 0, "编号必须是正整数")
    who = op["entityId"]
    target = op["targetId"]
    gid = op["graphId"]
    demand(who != target, "不能跟随自己")
    offset = op["offset"]
    demand(isinstance(offset, list) and len(offset) == 3 and all(
        type(v) in (int, float) and math.isfinite(v) for v in offset
    ), "偏移须为三个有限数值")
    level, records, table = engine._read(data)
    demand(graph_ops._mode(data) == "beyond" and follower._at(level.raw, 43).data.startswith(b"7.2."),
           "仅支持超限 7.2")
    demand(gid not in table.graph_ids and gid != level.level_id, "图号已占用")
    by_id = {record.entity_id: record for record in records}
    role = target == actor_ops.CHARACTER
    if not role:
        demand(not follower.world._static_flag(follower.world._object(by_id, target)), "跟随目标须为动态物件或默认角色")
    obj = follower.world._object(by_id, who)
    demand(not follower.world._static_flag(obj), "跟随物件须为动态物件")
    demand(not follower.components.wrapper_indices(obj.fields, 7, 9), "跟随物件已有同类组件")
    options = candidates(records)
    demand(options, "请先在本关准备兼容的完整跟随组件")
    if "sourceEntityId" in op:
        source = op["sourceEntityId"]
        demand(source in options, "来源没有兼容的完整跟随组件")
    else:
        source = next(iter(options))
        demand(all(v == options[source] for v in options.values()), "存在不同的组件，请指定 sourceEntityId")
    part = options[source]
    changed, _ = follower.components._append_wrapper(data, who, 7, 9, part)
    edited = follower.geometry.read_entity_records_blob(changed)
    expected = list(obj.fields)
    expected.insert(follower.components.group_indices(expected, 7)[-1] + 1, part)
    demand([x.entity_id for x in records] == [x.entity_id for x in edited] and all(
        x.fields == (expected if x.entity_id == who else by_id[x.entity_id].fields) for x in edited
    ), "跟随组件写入改变了其他字段")

    entity = {"node": 75, "args": {"0": who}}
    follow = {"node": 668, "args": {
        "0": entity, "1": {"from": "event", "port": 0}, "2": "default",
        "3": {"vector3": offset}, "4": {"vector3": [0.0, 0.0, 0.0]}, "5": 1200, "6": 1100,
    }}
    activate = {"node": 365, "args": {"0": entity, "1": 9, "2": True}}
    writer = actor_ops if role else logic_ops
    final, receipt = writer.apply(changed, {
        "op": "character.when" if role else "logic.when", "event": 71, "entityId": target,
        "name": "启动跟随", "graphId": gid, "actions": [follow, activate],
    })
    _, objects, _ = engine._read(final)
    objects = {item.entity_id: item for item in objects}
    demand(_part(objects[who]) == part, "跟随组件读回不一致")
    definitions = {n.definition_id for n in graph_ops._record(final, gid).nodes}
    demand({71, 75, 668, 365} <= definitions, "跟随事件图不完整")
    demand(gid in (engine._mounts(objects[target]) or ()), "目标未挂载事件图")
    return final, {"sourceEntityId": source, "graphId": gid, "readback": receipt, "runtimeVerified": False}
