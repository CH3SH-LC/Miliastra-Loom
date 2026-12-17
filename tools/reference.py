"""Read-only checks and reference queries for local projects."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import qx

sys.path.insert(0, str(HERE / "engine"))
import reference_public


def parse_object(raw):
    if len(raw) > qx.LIMIT:
        raise ValueError("每份 JSON 文件最多 4 MiB")
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=qx.unique_keys)
    if not isinstance(value, dict):
        raise ValueError("需要单个 JSON 对象")
    qx.verify_payload(value)
    return value


def describe(key):
    if not isinstance(key, str) or not key:
        raise ValueError("请在 key 中填写动作名或完整章节动作标识")
    rows = json.loads((HERE.parent / "catalog" / "actions.json").read_bytes())
    matches = [r for r in rows if r["artifact"] in ("local", "reference", "check")
               and key in (r["key"], r["action"])]
    if len(matches) != 1:
        raise ValueError("未找到唯一的只读动作，请查阅 tools/REFERENCE.md")
    return matches[0]


def dispatch(request):
    row = describe(request.get("key"))
    name = row["action"]
    needs_book = row["artifact"] == "reference" or name == "world.center"
    fields = {"key", "params"}
    if needs_book:
        fields.add("catalog")
    if row["baseRequired"]:
        fields.update(("base", "baseSha256"))
    if set(request) - fields:
        raise ValueError("该动作的顶层字段仅允许 " + "、".join(sorted(fields)))
    params = request.get("params", {})
    qx.validate_params(params, row["schema"])
    result = {"action": name, "artifact": row["artifact"], "runtimeVerified": False}
    if needs_book:
        if "catalog" not in request:
            raise ValueError("需用 catalog 指定自备的 workspace/ 资料文件，格式见 tools/REFERENCE.md")
        path = qx.checked_path(request["catalog"], ".json")
        with path.open("rb") as stream:
            raw = stream.read(qx.LIMIT + 1)
        details = reference_public.lookup(name, params, parse_object(raw))
        result["sourceSha256"] = hashlib.sha256(raw).hexdigest()
    elif row["baseRequired"]:
        if "base" not in request:
            raise ValueError("需用 base 指定 workspace/ 中的超限关卡副本")
        path = qx.checked_path(request["base"], ".gil")
        if path.stat().st_size >= 64 * 1024 * 1024:
            raise ValueError("副本应小于 64 MiB")
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if "baseSha256" in request and (
                not isinstance(request["baseSha256"], str) or request["baseSha256"].lower() != digest):
            raise ValueError("baseSha256 与副本不一致")
        details = reference_public.inspect(name, params, data, path)
        if qx.checked_path(request["base"], ".gil").read_bytes() != data:
            raise ValueError("检查期间副本内容发生变化，请重新运行")
        result["baseSha256"] = digest
    else:
        details = reference_public.evaluate(name, params)
    return {**result, **details}


def main():
    parser = argparse.ArgumentParser(description="在本地核对条件、查询自备资料或计算参数")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", metavar="workspace/request.json", help="UTF-8 请求文件")
    source.add_argument("--json", help="单个 JSON 请求")
    try:
        result = dispatch(parse_object(qx.read_input(parser.parse_args())))
        message = json.dumps({"ok": True, "result": result}, ensure_ascii=False, allow_nan=False)
        code = 0
    except Exception as exc:
        if isinstance(exc, OSError):
            error = "无法读取本地文件，请检查工作目录和权限"
        elif isinstance(exc, UnicodeError):
            error = "需要有效的 UTF-8 文本"
        elif isinstance(exc, ValueError):
            error = str(exc).replace(str(HERE.parent), ".").replace(HERE.parent.as_posix(), ".")
        else:
            error = "检查未完成，请核对输入结构及工具包完整性"
        message = json.dumps({"ok": False, "error": error[:1000]}, ensure_ascii=False)
        code = 1
    sys.stdout.buffer.write((message + "\n").encode("utf-8", "replace"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
