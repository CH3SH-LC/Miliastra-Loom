"""Re-run the offline checks without publishing or overwriting a level."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import qx
sys.path.insert(0, str(HERE / "engine"))
import offline


def run(base=None):
    available = offline.dispatch({"op": "list"})
    for key in available["actions"]:
        record = offline.dispatch({"op": "describe", "key": key})
        if record["key"] != key:
            raise ValueError("动作登记与说明不符")
    initial = None
    if base is not None:
        qx.checked_path(base, ".gil")
        initial = offline.dispatch({"op": "inspect", "base": base})["baseSha256"]
    results = []
    for key in available["nodes"]:
        row = offline.dispatch({"op": "describe", "key": key})
        if row["key"] != key or "schema" not in row:
            raise ValueError("节点登记与说明不符")
        result = {"key": key, "described": True}
        if initial:
            try:
                reply = offline.dispatch({
                    "op": "call", "base": base, "baseSha256": initial, "key": key,
                })
                build = reply["build"]
                result["offlineReadback"] = (
                    build["mode"] == "validate"
                    and build["output"] is None
                    and bool(reply["readback"])
                    and build["sha256"] != initial
                )
                result["editorPending"] = reply["editorPending"]
            except Exception:
                # A diagnostic request can expose local design details. Keep
                # this report limited to the variant key and boolean outcome.
                result["offlineReadback"] = False
        results.append(result)
    if initial and offline.dispatch({"op": "inspect", "base": base})["baseSha256"] != initial:
        raise ValueError("输入文件已改变")
    return {
        "actionsDescribed": len(available["actions"]),
        "nodesDescribed": len(results),
        "nodesChecked": len(results) if initial else 0,
        "nodesPassed": sum(r.get("offlineReadback", False) for r in results),
        "runtimeVerified": False,
        "variants": results,
    }


def main():
    parser = argparse.ArgumentParser(description="检查离线动作和节点的输入定义。指定 --base 后逐一预编节点。")
    parser.add_argument("--base", help="workspace/ 目录下的超限关卡副本")
    args = parser.parse_args()
    try:
        result = run(args.base)
    except Exception as exc:
        message = "本地文件访问失败" if isinstance(exc, OSError) else str(exc)
        sys.stderr.buffer.write((message + "\n").encode("utf-8", "replace"))
        return 1
    print(json.dumps(result, separators=(",", ":")))
    return int(result["nodesPassed"] != result["nodesChecked"])


if __name__ == "__main__":
    raise SystemExit(main())
