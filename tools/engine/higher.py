"""Chapter actions compiled through the same transaction as primitive operations."""
from __future__ import annotations

import math

from contracts import load

_ROUTES = load("actions")["chapters"]
OPS = {
    key: {
        "description": row["title"],
        "schema": row["schema"],
        "required": row["schema"]["required"],
        "optional": sorted(set(row["schema"]["properties"]) - set(row["schema"]["required"])),
    }
    for key, row in _ROUTES.items()
}


def validate(value, rule, path="params"):
    kind = rule.get("type")
    if "enum" in rule and value not in rule["enum"]:
        raise ValueError(f"{path} 超出选项范围")
    if "const" in rule and value != rule["const"]:
        raise ValueError(f"{path} 必须取指定值")
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path} 需要对象")
        missing = set(rule.get("required", ())) - value.keys()
        if missing:
            raise ValueError(f"{path} 缺少字段 {sorted(missing)}")
        fields = rule.get("properties", {})
        for key, item in value.items():
            if key not in fields and rule.get("additionalProperties") is False:
                raise ValueError(f"{path} 不接受字段 {key}")
            validate(item, fields.get(key, {}), path + "." + key)
    if kind == "array":
        if not isinstance(value, list) or not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", math.inf):
            raise ValueError(f"{path} 数组长度或类型错误")
        for i, item in enumerate(value):
            validate(item, rule.get("items", {}), f"{path}[{i}]")
    if kind in ("integer", "number"):
        if type(value) not in ((int,) if kind == "integer" else (int, float)) or not math.isfinite(value):
            raise ValueError(f"{path} 需要有限数字，类型为 {kind}")
        if not rule.get("minimum", -math.inf) <= value <= rule.get("maximum", math.inf):
            raise ValueError(f"{path} 数值超出范围")
        if value <= rule.get("exclusiveMinimum", -math.inf) or value >= rule.get("exclusiveMaximum", math.inf):
            raise ValueError(f"{path} 数值达到或超出禁止边界")
    if kind == "boolean" and type(value) is not bool:
        raise ValueError(f"{path} 需要布尔值")
    if kind == "string":
        if not isinstance(value, str) or "\0" in value or not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", math.inf):
            raise ValueError(f"{path} 字符串长度或内容错误")


def apply(data, op):
    action = op["op"]
    family, _, key = action.partition(".")
    params = {k: v for k, v in op.items() if k != "op"}
    details = _ROUTES[action]
    validate(params, details["schema"])
    if family == "combat":
        import combat
        return combat.build(key, params, data)
    if family == "world":
        import world
        return world.native(key, params, details["title"], data)
    if family == "ui":
        import ui
        return ui.gil_file({"action": action, "mode": details["artifact"]}, params, data)
    raise ValueError("没有相应的章节执行器")
