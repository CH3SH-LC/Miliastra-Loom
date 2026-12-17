"""Local computations. The CLI validates each parameter object against the catalog."""
from itertools import product
import math


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def label(value):
    return isinstance(value, str) and 0 < len(value) <= 80 and value.isprintable() and bool(value.strip())


def labels(values):
    return isinstance(values, list) and all(label(v) for v in values)


def lookup(name, p, book):
    """Project only the fields needed by the query, never any unrelated metadata."""
    for item in p.values():
        if isinstance(item, str):
            require(label(item), "筛选词应为非空可打印文本")
    if name == "world.center":
        entries = book.get("prefabs")
        require(isinstance(entries, list) and entries, "需要非空 prefabs 数组")
        found = []
        for row in entries:
            require(isinstance(row, dict), "素材应为对象")
            title = row.get("name", row.get("nameZh"))
            ident, category = row.get("templateId"), row.get("category")
            require(label(title) and label(category) and type(ident) is int and 0 < ident < 2**32,
                    "素材需要 name、category 和有效的 templateId")
            if (p["query"].casefold() in f"{title} {ident}".casefold()
                    and ("category" not in p or p["category"] == category)):
                found.append(dict(name=title, templateId=ident, category=category))
        return {"items": found[:p["count"]], "total": len(found)}

    if name in ("combat.idleBehavior", "combat.creatureSkills"):
        section = "actions" if name == "combat.idleBehavior" else "skills"
        actor = p["creature"]
        table = book.get(section)
        require(isinstance(table, dict) and actor in table, f"请先在 {section} 中登记该造物")
        rows = table[actor]
        if section == "actions":
            require(isinstance(rows, dict) and rows and
                    all(label(k) and labels(v) for k, v in rows.items()),
                    "行为资料需要模式名及对应的未入战行为数组")
            if "behaviorMode" in p:
                mode = p["behaviorMode"]
                require(mode in rows, "所选行为模式未登记")
                rows = {mode: rows[mode]}
            modes = [k for k, v in rows.items() if "idle" not in p or p["idle"] in v]
            return {"creature": actor, "matches": rows, "compatibleModes": modes}
        require(isinstance(rows, list) and rows, "需要非空技能数组")
        skills = []
        for row in rows:
            require(isinstance(row, dict) and label(row.get("name")) and labels(row.get("tags")),
                    "技能需要 name 与 tags 数组")
            if p.get("nameContains", "") in row["name"] and ("tag" not in p or p["tag"] in row["tags"]):
                skills.append({"name": row["name"], "tags": row["tags"]})
        return {"creature": actor, "skills": skills, "count": len(skills)}

    require(name == "combat.statusPool", "不支持该查询")
    effects = book.get("effects")
    require(isinstance(effects, dict) and effects and
            all(label(k) and labels(v) for k, v in effects.items()),
            "effects 需要类别及对应的效果名数组")
    matches = [{"category": k, "name": v} for k, names in effects.items()
               for v in names if p.get("contains", "") in v]
    result = {"matches": matches, "count": len(matches)}
    if "baseValue" in p:
        result["value"] = ((p["baseValue"] + p.get("delta", 0)) * (1 + p.get("adjustment", 0))
                           * p.get("factor", 1) + p.get("correction", 0))
        result["formula"] = "(基础值 + 变更量) × (1 + 调整率) × 倍率 + 修正值"
    else:
        require(not (set(p) - {"contains"}), "计算数值时必须提供 baseValue")
    return result


def save(p):
    from world_local import records
    return records("save", p)


def collab(p):
    occupied = set(p["reserved"])
    require(len(occupied) == len(p["reserved"]), "保留编号重复")
    segments = []
    for row in p["assignments"]:
        require(row["start"] + row["count"] <= 2**16, "申请的编号超出协作段边界")
        start = (1 << 30) | (row["typeId"] << 22) | (row["part"] << 16) | row["start"]
        ids = range(start, start + row["count"])
        require(occupied.isdisjoint(ids), "申请区间与保留编号或其他区间冲突")
        occupied.update(ids)
        segments.append(dict(**row, firstId=start, lastId=ids[-1]))
    return dict(segments=segments, newIds=len(occupied) - len(p["reserved"]))


def multiplayer(p):
    ready, left, pending = p["ready"], p["left"], p["pendingSeconds"]
    require(len(set(ready)) == len(ready) and len(set(left)) == len(left), "人员名单含重复成员")
    require(set(left) <= set(ready), "离场成员必须出现在准备名单中")
    require(len(ready) <= p["seats"], "准备成员超出席位数")
    require(len(pending) <= p["invitedToday"], "等待答复人数超过邀请数")
    active = [n for n in ready if n not in left]
    return dict(host=p["hostName"], active=active, hostParticipates=p["hostName"] in active,
                expiredIndices=[i for i, n in enumerate(pending) if n >= 15],
                dailyInvitesLeft=16 - p["invitedToday"], hostRetryAllowed=not left,
                needsLevelGroupCheck=True)


def force(p):
    source = p["source"]
    target = [a + b for a, b in zip(p["anchor"], p["offset"])]
    path = [t - s for t, s in zip(target, source)]
    distance = math.hypot(*path)
    needed = max(0.0, distance - p["radius"])
    travel = min(needed, p["speed"] * p["holdSeconds"])
    endpoint = [s + d * travel / distance for s, d in zip(source, path)] if distance else source
    return dict(target=target, initialDistance=distance, travel=travel,
                reachesRadius=travel >= needed, minSecondsToRadius=needed / p["speed"],
                reachableIn30Seconds=needed <= 30 * p["speed"], endpoint=endpoint,
                remainingToRadius=needed - travel, writesComponent=False)


def evaluate(name, p):
    if name == "world.early":
        history = p["history"] + [p["next"]]
        if "正式" in history:
            require("先行体验" not in history[history.index("正式"):], "正式版本不能回到先行体验")
        return dict(validatedHistory=history, isFirstRelease=len(history) == 1)
    handlers = {"world.collab": collab, "world.save": save,
                "world.multiplayer": multiplayer, "combat.creatureForce": force}
    require(name in handlers, "不支持该计算")
    return handlers[name](p)


def push_region(p, entities):
    import media_ops

    hosts = [e for e in entities if e.entity_id == p["entityId"]]
    require(len(hosts) == 1 and all(hosts[0].component(5, k) is not None for k in (81, 82)),
            "需要同时配置技能与 AI 的造物实例")
    sockets = media_ops.inspect_entity(hosts[0])["attachmentIds"]
    require(p["socket"] in sockets, "该造物没有此挂点，请先 inspect 核对 attachmentIds")
    angle = math.radians(p["yawDegrees"])
    c, s = math.cos(angle), math.sin(angle)
    x0, y0, z0 = p["socketPosition"]

    def world(x, y, z):
        return [x0 + x*c + z*s, y0 + y, z0 - x*s + z*c]

    corners = [world(*(offset + sign * size / 2
                       for offset, sign, size in zip(p["offset"], signs, p["size"])))
               for signs in product((-1, 1), repeat=3)]
    low, high = list(map(min, zip(*corners))), list(map(max, zip(*corners)))
    return dict(entityId=p["entityId"], socket=p["socket"], attachmentIds=sockets,
                center=world(*p["offset"]), corners=corners, writesComponent=False,
                aabb=dict(min=low, max=high, size=[u - v for u, v in zip(high, low)]))


def inspect(name, p, data, path):
    import engine

    require(engine._check(path, path, None)["mode"] == "beyond", "需提供结构完整的超限关卡副本")
    if name == "world.load":
        from world_codec import load_report
        return load_report(data, p)
    _, entities, _ = engine._read(data)
    if name == "combat.pushRegion":
        return push_region(p, entities)
    require(name == "combat.saveInspect", "不支持该检查")
    from combat_save import inventory
    return {"structures": inventory(data)}
