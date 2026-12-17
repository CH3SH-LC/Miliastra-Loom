"""Offline SDK command line. Paths are relative to the distribution root."""
from __future__ import annotations

import argparse
import importlib.util
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sys


ROOT = Path(__file__).resolve().parents[1]
LIMIT = 4 * 1024 * 1024
RESERVED = re.compile(
    r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³])(?:\.|$)", re.I)
BAD_CHAR = re.compile(r'[\x00-\x1f\x7f\\:*?"<>|]')
OPS = ("list", "describe", "inspect", "inspect_graph", "call", "graph", "batch", "export")
NO_FILE_ARGS = frozenset({
    "base", "out", "profile", "sourceFile", "sourcePath", "inputFile", "outputFile",
    "filePath", "file", "pathToFile", "savePath", "outputPath", "basePath"
})


def checked_path(value: object, suffix: str, *, new: bool = False) -> Path:
    """Require existing, ordinary parents, no aliases and no output replacement."""
    if not isinstance(value, str) or BAD_CHAR.search(value):
        raise ValueError("路径只允许 workspace/ 下的相对路径，分隔符使用 /")
    parts = value.split("/")
    if (len(parts) < 2 or parts[0] != "workspace" or
            any(not part or part[-1] in " ." or RESERVED.match(part) for part in parts)):
        raise ValueError("路径应为 workspace/ 下的普通文件，不能含有空段或上级目录")
    if Path(parts[-1]).suffix.lower() != suffix:
        raise ValueError("需要 " + suffix + " 文件")
    target = ROOT
    for i, part in enumerate(parts):
        target /= part
        final = i == len(parts) - 1
        try:
            info = target.lstat()
        except FileNotFoundError:
            if final and new:
                return target
            raise ValueError("文件或父目录不存在，请先在 workspace/ 中准备输入和输出目录") from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024):
            raise ValueError("路径中不能含有链接或重解析点")
        if target.resolve(strict=True) != target:
            raise ValueError("路径指向其他位置")
        if not final:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("路径中的父级必须是目录")
        elif new:
            raise ValueError("拒绝覆盖已有文件，请另选输出文件名")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("输入必须是普通文件，不能使用硬链接")
    return target


def unique_keys(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError("JSON 含重复键")
        obj[key] = value
    return obj


def verify_payload(value, *, top: bool = True, depth: int = 0):
    if depth > 64:
        raise ValueError("请求嵌套过深")
    if isinstance(value, dict):
        for key, item in value.items():
            if key in NO_FILE_ARGS and not (top and key in ("base", "out")):
                # Some data fields also use short names such as 'base' for numbers.
                if key == "sourceFile" or (isinstance(item, str) and item):
                    raise ValueError("文件参数仅允许位于顶层 base 或 out")
            verify_payload(item, top=False, depth=depth + 1)
    elif isinstance(value, list):
        for item in value:
            verify_payload(item, top=False, depth=depth + 1)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("请求含非有限数字")
    elif isinstance(value, str):
        value.encode("utf-8", errors="strict")


def verify_recovery(request):
    """One explicitly hashed input copy is permitted for this single action."""
    key = request.get("key", request.get("action"))
    if request["op"] != "call" or key not in (
            "skill.recoverDraft", "mho81frl33im/skill.recoverDraft"):
        return request
    if ("key" in request) == ("action" in request):
        raise ValueError("请选择唯一的恢复操作名")
    params = request.get("params")
    if not isinstance(params, dict):
        raise ValueError("请提供恢复参数 params")
    signature = params.get("sourceSha256")
    if not isinstance(signature, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", signature):
        raise ValueError("请提供来源副本的完整 sourceSha256")
    source = checked_path(params.get("sourceFile"), ".gil")
    base = checked_path(request.get("base"), ".gil")
    if source.samefile(base):
        raise ValueError("来源与目标须为两个不同的副本")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    if digest.hexdigest() != signature.lower():
        raise ValueError("来源副本摘要不匹配")
    return {**request, "params": {k: v for k, v in params.items() if k != "sourceFile"}}


def resolve_export(key):
    """Accept only exact chapter/action pairs present in the public catalog."""
    if not isinstance(key, str) or "/" not in key:
        return key
    rows = json.loads((ROOT / "catalog" / "actions.json").read_bytes())
    for row in rows:
        if row["key"] == key and row["entrypoint"] == "export":
            return row["action"]
    return key


def validate_request(raw: bytes) -> dict:
    if len(raw) > LIMIT:
        raise ValueError("请求大小超过 4 MiB")
    request = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(request, dict) or request.get("op") not in OPS:
        raise ValueError("请求的 op 必须是 " + "、".join(OPS))
    verify_payload(verify_recovery(request))
    if "base" in request:
        checked_path(request["base"], ".gil")
    if "out" in request and request["op"] == "export":
        suffix = ".csv" if resolve_export(request.get("action", request.get("key"))) == "ui.localize" else ".lua"
        checked_path(request["out"], suffix, new=True)
    elif "out" in request:
        if request["op"] not in ("call", "graph", "batch"):
            raise ValueError("只读操作不能指定输出文件")
        checked_path(request["out"], ".gil", new=True)
    if "baseSha256" in request:
        if not isinstance(request["baseSha256"], str) or not re.fullmatch(
                r"[A-Fa-f0-9]{64}", request["baseSha256"]):
            raise ValueError("baseSha256 需要 64 位十六进制摘要")
    return request


def read_input(args):
    if args.file is not None:
        with checked_path(args.file, ".json").open("rb") as stream:
            return stream.read(LIMIT + 1)
    if args.json is not None:
        return args.json.encode("utf-8")
    if sys.stdin.isatty():
        raise ValueError("请用 --file、--json 或标准输入提供 JSON 请求")
    return sys.stdin.buffer.read(LIMIT + 1)


def validate_params(params, schema):
    """Use the same parameter checks as the read-only interface."""
    module = importlib.util.spec_from_file_location("catalog_reader", ROOT / "qx.py")
    catalog = importlib.util.module_from_spec(module)
    module.loader.exec_module(catalog)
    errors = catalog.validate(params, schema)
    if errors:
        raise ValueError("，".join(errors[:12]))


def dispatch(request):
    import ui_lua_public as exports
    op = request["op"]
    key = request.get("key", request.get("action"))
    if op in ("export", "describe"):
        key = resolve_export(key)
    if op == "export" or (op == "describe" and key in exports.EXPORTS):
        if ("key" in request) == ("action" in request):
            raise ValueError("请使用 key 或 action 指定一个导出操作")
        allowed = {"op", "key", "action"}
        if op == "export":
            allowed.update(("params", "out"))
        if set(request) - allowed or key not in exports.EXPORTS:
            raise ValueError("请检查导出操作名和参数位置")
        spec = exports.describe(key)
        if op == "describe":
            return spec
        params = request.get("params")
        validate_params(params, spec["schema"])
        content, result = exports.render(key, params)
        result.update(action=key, bytes=len(content), installed=False, runtimeVerified=False)
        if "out" in request:
            target = checked_path(request["out"], exports.EXPORTS[key], new=True)
            with target.open("xb") as stream:
                stream.write(content)
            if target.read_bytes() != content:
                raise ValueError("导出文件回读不一致")
            result["out"] = request["out"]
        else:
            result["content"] = content.decode("utf-8")
        return result

    import offline
    result = offline.dispatch(request)
    if op == "list":
        result["exports"] = sorted(exports.EXPORTS)
        result["exportCount"] = len(exports.EXPORTS)
    return result


def main():
    parser = argparse.ArgumentParser(description="在本地关卡副本上调用离线 SDK，默认从标准输入读取 JSON。")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", metavar="workspace/request.json", help="UTF-8 请求文件")
    source.add_argument("--json", help="单个 JSON 对象")
    args = parser.parse_args()
    try:
        request = validate_request(read_input(args))
        sys.path.insert(0, os.fspath(ROOT / "tools" / "engine"))
        result = dispatch(request)
        response = {"ok": True, "result": result}
        message = json.dumps(response, ensure_ascii=False, allow_nan=False)
        code = 0
    except Exception as exc:
        if isinstance(exc, OSError):
            error = "本地文件读写失败，请检查文件、权限和目录"
        elif isinstance(exc, UnicodeError):
            error = "请使用有效的 UTF-8 文本"
        else:
            error = str(exc).replace(os.fspath(ROOT), ".").replace(ROOT.as_posix(), ".")
        message = json.dumps({"ok": False, "error": error[:1000]}, ensure_ascii=False)
        code = 1
    sys.stdout.buffer.write((message + "\n").encode("utf-8", "replace"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
