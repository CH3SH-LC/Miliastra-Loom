"""Local entry points for reading, validating and writing independent level copies."""

from __future__ import annotations

import re
import json
from functools import lru_cache
from pathlib import Path
from copy import deepcopy

from contracts import load
import chapters
import engine
import sdk_graph
import sdk_nodes


@lru_cache(maxsize=1)
def _descriptions():
    path = Path(__file__).resolve().parents[2] / "catalog" / "actions.json"
    return {r["action"]: r["schema"] for r in json.loads(path.read_bytes())}


def _fields(request, supported, required=()):
    unexpected = sorted(set(request) - {"op"} - set(supported))
    missing = sorted(set(required) - set(request))
    if missing:
        raise ValueError("缺少字段 " + ", ".join(missing))
    if unexpected:
        raise ValueError("未知字段 " + ", ".join(unexpected))


def _key(request):
    if ("key" in request) == ("action" in request):
        raise ValueError("请指定 key 或 action，两者只能填写一个")
    name = request.get("key", request.get("action"))
    if not isinstance(name, str) or not name or name.count("/") > 1:
        raise ValueError("无效的接口名称")
    if "/" in name:
        # The directory groups shared actions by chapter. It does not select
        # different writers for the same action in different chapters.
        if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.]+", name):
            raise ValueError("需要 章节编号/动作名")
        routes = load("actions")["routes"]
        if name not in routes:
            raise ValueError("章节与动作不匹配，请先在目录中查询完整键名")
        name = routes[name]
    return name


def _params(request):
    value = request.get("params", {})
    if not isinstance(value, dict):
        raise ValueError("params 必须是对象")
    return deepcopy(value)


def _io(request):
    if "out" in request and "baseSha256" not in request:
        raise ValueError("写出前请先 inspect 并填写 baseSha256")
    if "baseSha256" in request and not re.fullmatch(r"[0-9A-Fa-f]{64}", str(request["baseSha256"])):
        raise ValueError("baseSha256 需要 64 位十六进制摘要")
    engine.project_path(request["base"], ".gil")
    if "out" in request:
        engine.project_path(request["out"], ".gil", output=True)
    return {k: request[k] for k in ("base", "baseSha256", "out") if k in request}


def _steps(steps, io, actions):
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps 必须是非空数组")
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.get("op") not in actions:
            raise ValueError(f"第 {i} 步不是可执行动作，请用 list 查询")
    spec = {"steps": steps, "base": io["base"]}
    if "baseSha256" in io:
        spec["baseSha256"] = io["baseSha256"]
    plan = engine.load_spec(inline=chapters.compact(spec))
    result = engine.compile_level(plan, output=io.get("out"))
    return {**result, "runtimeVerified": False}


def dispatch(request):
    """Execute a JSON request accepted by the console's file and value checks."""
    if not isinstance(request, dict):
        raise ValueError("需要单个请求对象")
    op = request.get("op")
    if op == "inspect":
        _fields(request, ("base", "offset", "limit"), ("base",))
        _io(request)
        offset, limit = request.get("offset", 0), request.get("limit", 50)
        if type(offset) is not int or type(limit) is not int:
            raise ValueError("offset 和 limit 必须是整数")
        return engine.inspect_level(request["base"], offset=offset, limit=limit)
    if op == "inspect_graph":
        _fields(request, ("base", "graphId"), ("base", "graphId"))
        _io(request)
        if type(request["graphId"]) is not int:
            raise ValueError("graphId 必须是整数")
        return sdk_graph.inspect_graph(request["base"], request["graphId"])

    actions, _ = engine.operations()
    nodes = chapters.nodes()
    if op == "list":
        _fields(request, ())
        return {
            "actions": sorted(actions),
            "nodes": sorted(nodes),
            "actionCount": len(actions),
            "nodeCount": len(nodes),
            "graphKinds": [20000, 20001, 20002, 20007],
            "runtimeVerified": False,
        }
    if op == "describe":
        _fields(request, ("key", "action"))
        key = _key(request)
        if key == "graph":
            return sdk_graph.describe()
        if key in nodes:
            return sdk_nodes.describe(key)
        if key in actions:
            item = deepcopy(actions[key])
            if "schema" not in item:
                item["schema"] = deepcopy(_descriptions()[key])
            item.setdefault("required", item["schema"].get("required", []))
            item.setdefault("optional", sorted(set(item["schema"].get("properties", {})) - set(item["required"])))
            return {"key": key, "action": key, **item, "runtimeVerified": False}
        raise ValueError("此接口没有离线执行器，请用 list 查看支持的接口")

    fields = ("base", "baseSha256", "out")
    if op == "graph":
        _fields(request, (*fields, "params"), ("base", "params"))
        params = _params(request)
        if "profile" in params:
            raise ValueError("仅支持单份关卡副本")
        return sdk_graph.graph(params, **_io(request))
    if op == "batch":
        if any(isinstance(s, dict) and s.get("op") == "skill.recoverDraft" for s in request.get("steps", ())):
            raise ValueError("技能恢复仅支持单次 call")
        _fields(request, (*fields, "steps"), ("base", "steps"))
        return _steps(request["steps"], _io(request), actions)
    if op == "call":
        _fields(request, (*fields, "key", "action", "params"), ("base",))
        key = _key(request)
        params = _params(request)
        if key in nodes:
            return sdk_nodes.call(key, params, **_io(request))
        if key not in actions:
            raise ValueError("此接口没有离线执行器，请用 list 查看支持的接口")
        if key == "skill.recoverDraft":
            if "baseSha256" not in request:
                raise ValueError("请先检查当前和旧版副本，并提供各自的摘要")
            source = engine.project_path(params.get("sourceFile"), ".gil")
            current = engine.project_path(request["base"], ".gil")
            if source.stat().st_nlink != 1 or current.stat().st_nlink != 1:
                raise ValueError("不接受多重硬链接")
            if source.samefile(current):
                raise ValueError("需要不同的当前副本和旧版副本")
            if not re.fullmatch(r"[a-fA-F0-9]{64}", str(params.get("sourceSha256", ""))):
                raise ValueError("请提供旧版副本的 sourceSha256")
        if "op" in params:
            raise ValueError("params 内不能再指定 op")
        return _steps([{"op": key, **params}], _io(request), actions)
    raise ValueError("未知请求，请使用 list 查询接口")
