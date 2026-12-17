"""Read-only search over the portable catalog and local knowledge index."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import unicodedata

HOME = Path(__file__).resolve().parent
CATEGORIES = ("nodes", "actions", "chapters", "enums", "knowledge", "boundaries")
GRAPH_KINDS = (20000, 20001, 20002, 20007)


def read(path):
    return json.loads(path.read_bytes())


def load_catalog():
    catalog = HOME / "catalog"
    data = {key: read(catalog / (key + ".json"))
            for key in ("actions", "chapters", "enums", "nodes", "intents")}
    data["boundaries"] = read(catalog / "entries.json")
    index = HOME / "knowledge" / "MACHINE-INDEX.json"
    data["knowledge"] = read(index)["entries"] if index.exists() else []
    return data


def compact(row, keys):
    return {k: row[k] for k in keys.split() if k in row}


def summary(kind, row):
    if kind == "knowledge":
        result = compact(row, "id title summary topic")
        result["path"] = "knowledge/" + row["path"]
        return result
    if kind in ("nodes", "boundaries"):
        return compact(row, "key name definitionId graphKind graphName family editorBinding notes")
    if kind == "actions":
        return compact(row, "key action chapter title purpose artifact baseRequired sdkCall sdkExport entrypoint")
    if kind == "enums":
        return dict(compact(row, "id name"), key=f"enum:{row['id']}")
    return row


def norm(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", str(text)).casefold()
                   if ch.isalnum())


def pairs(text):
    return {text[i:i + 2] for i in range(len(text) - 1)}


def rank(query, graph_kind, data, limit):
    if len(query) > 2000:
        raise ValueError("查询内容最多 2000 字，请仅保留需求关键词")
    needle = norm(query)
    if not needle:
        raise ValueError("请提供关键词、操作名或节点编号")
    raw = query.strip().casefold()
    fragments = pairs(needle)

    def score(field):
        value = norm(field)
        if not value:
            return 0
        if value == needle:
            return 90
        if len(value) >= 2 and value in needle:
            return 17 + min(len(value), 18) * 3
        if needle in value:
            return 12 + min(len(needle), 18) * 2
        shared = len(fragments.intersection(pairs(value)))
        return min(shared, 8) * 2

    def direct(*values):
        return 1000 if raw in {str(v).casefold() for v in values} else 0

    def highest(fields):
        return max((score(item) for item in fields), default=0)

    def best(kind, rows, key):
        ranked = [(key(row), row) for row in rows]
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        found = []
        seen = set()
        for weight, row in ranked:
            if not weight or len(found) == limit:
                break
            if kind == "actions":
                if row["action"] in seen:
                    continue
                seen.add(row["action"])
            found.append(summary(kind, row))
        return found

    # Repeated synonyms do not count as independent evidence for a match.
    actions = {}
    nodes = {}
    topics = {}

    def link(table, names, weight):
        if weight <= 0:
            return
        for order, name in enumerate(names):
            credit = weight * 6 / (6 + order)
            table[name] = max(table.get(name, 0), credit)

    for intent in data["intents"]:
        matched = [len(token) for word in intent["terms"] if (token := norm(word)) in needle and token]
        if matched:
            weight = 34 + max(matched) * 6 + min(len(matched), 4) * 3
            link(actions, intent["actions"], weight)
            link(nodes, intent["nodes"], weight)
            link(topics, intent.get("entries", []), weight * 1.4)

    def kb_score(entry):
        title = score(entry["title"])
        hints = max(highest(entry["keywords"]), highest(entry["questions"]))
        references = max(highest(entry["actions"]), highest(entry["nodes"]))
        guided = max([actions.get(k, 0) for k in entry["actions"]] +
                     [nodes.get(int(k.split(":")[0]), 0) for k in entry["nodes"]] + [0])
        return (direct(entry["id"], entry["title"]) + topics.get(entry["id"], 0) +
                max(hints, title, references) +
                0.3 * (title + score(entry["summary"])) + 0.45 * guided)

    def action_score(row):
        return (direct(row["key"], row["action"], row["title"]) +
                max(score(row["action"]), score(row["title"]), score(row["purpose"])) +
                actions.get(row["action"], 0))

    def node_score(row):
        return (direct(row["name"], row["key"], row["definitionId"]) +
                max(score(row["name"]), score(row.get("family", "")) * 0.25) +
                nodes.get(row["definitionId"], 0))

    def chapter_score(row):
        return (direct(row["key"], row["title"]) + score(row["title"]) +
                max((actions.get(k, 0) for k in row["actions"]), default=0) * 0.5)

    def enum_score(row):
        return (direct(f"enum:{row['id']}", row["name"]) + score(row["name"]) +
                0.5 * highest(opt["name"] for opt in row["options"]))

    results = {
        "entries": best("knowledge", data["knowledge"], kb_score),
        "actions": best("actions", data["actions"], action_score),
        "chapters": best("chapters", data["chapters"], chapter_score),
        "enums": best("enums", data["enums"], enum_score)
    }
    for group in ("nodes", "boundaries"):
        rows = (row for row in data[group] if graph_kind in (None, row["graphKind"]))
        results[group] = best(group, rows, node_score)
    return results


def describe(key, data):
    for kind in ("nodes", "boundaries"):
        for row in data[kind]:
            if key == row["key"]:
                pins = row.get("valueInputs", []) + row.get("valueOutputs", []) + row.get("undeterminedPorts", [])
                used = {p.get("enumGroup") for p in pins}
                groups = [e for e in data["enums"] if e["id"] in used]
                return dict(row, kind="node" if kind == "nodes" else "boundary", enums=groups)
    matches = [r for r in data["actions"] if key in (r["key"], r["action"])]
    if matches:
        result = dict(matches[0], kind="action")
        if len(matches) > 1:
            result["chapters"] = [compact(row, "key title chapter") for row in matches]
        return result
    for row in data["chapters"]:
        if key == row["key"]:
            return dict(row, kind="chapter")
    for row in data["enums"]:
        if key == f"enum:{row['id']}":
            return dict(row, kind="enum")
    for row in data["knowledge"]:
        if key == row["id"]:
            return dict(row, kind="knowledge", path="knowledge/" + row["path"])
    raise ValueError("未找到该标识，请先使用 find，再复制命中项的 key 或 id")


def expect(ok, message):
    if not ok:
        raise ValueError("目录校验失败，" + message)


def validate(value, spec, path="$"):
    """Only the JSON Schema keywords present in this distribution are supported."""
    errors = []
    expected = spec.get("type")
    accepted = {
        "number": type(value) in (int, float), "integer": type(value) is int,
        "boolean": type(value) is bool, "string": isinstance(value, str),
        "array": isinstance(value, list), "object": isinstance(value, dict)
    }
    kinds = [expected] if isinstance(expected, str) else expected
    if kinds and not any(accepted[k] for k in kinds):
        return [f"{path} 需要 {' / '.join(kinds)}"]
    if "enum" in spec and not any(type(option) is type(value) and option == value
                                  for option in spec["enum"]):
        errors.append(f"{path} 超出枚举范围")
    if isinstance(value, dict):
        fields = spec.get("properties", {})
        errors += [f"{path}.{key} 为必填项" for key in spec.get("required", []) if key not in value]
        for key, item in value.items():
            rule = fields.get(key, spec.get("additionalProperties", True))
            if rule is False:
                errors.append(f"{path}.{key} 是未声明的字段")
            if isinstance(rule, dict):
                errors += validate(item, rule, f"{path}.{key}")
    if isinstance(value, list) and "items" in spec:
        for i, item in enumerate(value):
            errors += validate(item, spec["items"], f"{path}[{i}]")
    if isinstance(value, (list, str)) or type(value) in (int, float):
        size = len(value) if isinstance(value, (list, str)) else value
        suffix = "Length" if isinstance(value, str) else "Items" if isinstance(value, list) else "imum"
        for operator in ("min", "max"):
            key = operator + suffix
            if key in spec and (size < spec[key] if operator == "min" else size > spec[key]):
                errors.append(f"{path} 不满足 {key}={spec[key]}")
    for keyword in ("oneOf", "anyOf"):
        if keyword in spec:
            count = sum(not validate(value, branch, path) for branch in spec[keyword])
            if not count or (keyword == "oneOf" and count != 1):
                errors.append(f"{path} 不满足 {keyword} 条件")
    return errors


def parse_params(params):
    def unique(items):
        result = dict(items)
        if len(items) != len(result):
            raise ValueError("参数含重复键")
        return result

    def finite(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("参数含非有限数字")
        return value

    if params is None and sys.stdin.isatty():
        raise ValueError("请从标准输入提供参数 JSON，或使用 --params")
    limit = 1024 * 1024
    raw = params.encode("utf-8") if params is not None else sys.stdin.buffer.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("参数大小超过 1 MiB")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                          parse_float=finite, parse_constant=finite)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise ValueError("需要 UTF-8 编码的有效 JSON 参数对象") from None


def validate_action(key, params, data):
    row = describe(key, data)
    if row["kind"] != "action":
        raise ValueError("仅支持校验动作参数，请给出动作名称或章节动作标识")
    errors = validate(params, row["schema"])
    if errors:
        raise ValueError("，".join(errors[:12]))
    return {"action": row["action"], "scope": "仅校验目录声明的参数结构，未检查实际资源、SDK 支持或运行条件。"}


def check(data):
    counts = {k: len(value) for k, value in data.items()}
    for name, count in (("nodes", 915), ("actions", 265), ("chapters", 152),
                        ("enums", 110), ("boundaries", 3)):
        expect(counts[name] == count, name + " 数量异常")
    for name in CATEGORIES:
        key = "id" if name in ("enums", "knowledge") else "key"
        expect(len({r[key] for r in data[name]}) == counts[name], name + " 标识重复")
    nodes = data["nodes"] + data["boundaries"]
    node_keys = {n["key"] for n in nodes}
    defs = {n["definitionId"] for n in data["nodes"]}
    counts["definitions"] = len(defs)
    expect(len(defs) == 801 and len(node_keys) == len(nodes), "节点定义数量或标识异常")
    enums = {e["id"] for e in data["enums"]}
    for n in nodes:
        expect(n["key"] == f"{n['definitionId']}:{n['graphKind']}" and
               n["graphKind"] in GRAPH_KINDS, "节点和图类型不一致")
        for pin in n.get("valueInputs", []) + n.get("valueOutputs", []) + n.get("undeterminedPorts", []):
            expect(pin.get("enumGroup") in enums | {None}, "端口引用了未知枚举")
    actions = {row["action"] for row in data["actions"]}
    counts["actionNames"] = len(actions)
    counts["sdkCallNames"] = len({row["action"] for row in data["actions"] if row["sdkCall"]})
    by_entrypoint = {}
    for name in ("call", "export", "reference", "manual"):
        bucket = {row["action"] for row in data["actions"] if row["entrypoint"] == name}
        by_entrypoint[name] = len(bucket)
    expect(sum(by_entrypoint.values()) == len(actions), "动作入口不完整或有冲突")
    chapter_ops = {(row["key"], name) for row in data["chapters"] for name in row["actions"]}
    expect(chapter_ops == {(r["chapter"], r["action"]) for r in data["actions"] if r["chapter"]},
           "章节和动作的关联不一致")
    schemas = {}
    for row in data["actions"]:
        name = row["action"]
        expect(schemas.setdefault(name, row["schema"]) == row["schema"], "同名动作的参数不一致")
        expect(row["purpose"] and row["schema"], "动作缺少用途或参数")
        expect(row["sdkCall"] is (row["entrypoint"] == "call") and
               row["sdkExport"] is (row["entrypoint"] == "export"), "SDK 支持状态不一致")
        if "exampleParams" in row:
            expect(not validate(row["exampleParams"], row["schema"]), "动作示例不满足参数声明")
    all_defs = {n["definitionId"] for n in nodes}
    for row in data["intents"]:
        expect(set(row["actions"]) <= actions and set(row["nodes"]) <= all_defs,
               "检索词引用了未知动作或节点")
    ids = {r["id"] for r in data["knowledge"]}
    expect(ids, "缺少知识索引或知识条目")
    for row in data["intents"]:
        expect(set(row.get("entries", [])) <= ids, "检索词引用了未知知识条目")
    directory = (HOME / "knowledge" / "entries").resolve()
    for row in data["knowledge"]:
        path = (HOME / "knowledge" / row["path"]).resolve()
        expect(path.is_relative_to(directory) and path.suffix == ".md" and path.is_file(),
               "知识文件不存在或路径越界")
        expect(set(row["related"]) <= ids, "知识条目关联不存在")
        expect(set(row["actions"]) <= actions, "知识条目引用了未知动作")
        expect(set(row["nodes"]) <= node_keys, "知识条目引用了未知节点")
    graphs = {str(k): sum(n["graphKind"] == k for n in data["nodes"]) for k in GRAPH_KINDS}
    return {"counts": counts, "nodesByGraphKind": graphs, "actionNamesByEntrypoint": by_entrypoint,
            "scope": "校验目录结构、数量和索引引用，未执行任何关卡操作。"}


def main():
    parser = argparse.ArgumentParser(description="离线查询千星奇域节点、动作和知识条目。输出 UTF-8 JSON。")
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("find", help="用中文描述需求或给出关键词")
    find.add_argument("query")
    show = commands.add_parser("describe", help="查询完整参数与索引信息")
    show.add_argument("key")
    listing = commands.add_parser("list", help="分页浏览")
    listing.add_argument("category", nargs="?", default="nodes", choices=CATEGORIES)
    listing.add_argument("--offset", type=int, default=0)
    verify = commands.add_parser("check", help="校验本地目录与知识索引的引用关系")
    valid = commands.add_parser("validate", help="校验动作的参数结构，不读取任何关卡文件")
    valid.add_argument("key")
    valid.add_argument("--params", help="仅参数对象，省略时读取标准输入")
    for command in (find, show, listing, verify, valid):
        command.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    for command, limit in ((find, 5), (listing, 20)):
        command.add_argument("--limit", type=int, default=limit)
        command.add_argument("--graph-kind", type=int, choices=GRAPH_KINDS)
    args = parser.parse_args()
    try:
        data = load_catalog()
        if not 1 <= getattr(args, "limit", 1) <= 1000 or getattr(args, "offset", 0) < 0:
            raise ValueError("limit 范围为 1 至 1000，offset 需要大于或等于 0")
        if args.command == "find":
            result = rank(args.query, args.graph_kind, data, args.limit)
        elif args.command == "describe":
            result = describe(args.key, data)
        elif args.command == "validate":
            result = validate_action(args.key, parse_params(args.params), data)
        elif args.command == "check":
            result = check(data)
        else:
            rows = data[args.category]
            if args.graph_kind is not None:
                if args.category not in ("nodes", "boundaries"):
                    raise ValueError("仅节点与边界条目可按图类型筛选")
                rows = [row for row in rows if row["graphKind"] == args.graph_kind]
            result = {"category": args.category, "total": len(rows), "offset": args.offset,
                      "items": [summary(args.category, row)
                                for row in rows[args.offset:args.offset + args.limit]]}
        response = dict(result, ok=True)
    except (FileNotFoundError, OSError, KeyError, TypeError, json.JSONDecodeError):
        response = {"ok": False, "error": "本地资料缺失或格式有误，请检查 catalog 和 knowledge 目录"}
    except ValueError as exc:
        response = {"ok": False, "error": str(exc)}
    message = json.dumps(response, ensure_ascii=False, allow_nan=False)
    sys.stdout.buffer.write((message + "\n").encode("utf-8", "replace"))
    return 0 if response["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
