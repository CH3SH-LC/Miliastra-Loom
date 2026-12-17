"""Generate Lua 5.3 source and translated CSV text without executing either."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from textwrap import indent


KINDS = ("hint", "animation", "fullscreen", "container", "image", "button",
         "cursor", "reference", "text", "scroll", "grid")
EXPORTS = {"ui.lua." + name: ".lua" for name in KINDS}
EXPORTS["ui.localize"] = ".csv"


def describe(action):
    path = Path(__file__).resolve().parents[2] / "catalog" / "actions.json"
    rows = json.loads(path.read_bytes())
    row = next(r for r in rows if r["action"] == action)
    return {"op": "export", "action": action, "schema": row["schema"],
            "description": row["purpose"], "extension": EXPORTS[action],
            "installed": False, "runtimeVerified": False}


def literal(value):
    """Escape Lua string data, including decimal escapes for control bytes."""
    if type(value) in (int, bool):
        return str(value).lower()
    if not isinstance(value, str):
        raise ValueError("需要字符串、整数或布尔值")
    escaped = []
    for ch in value:
        if ch in ('"', "\\"):
            escaped.append("\\" + ch)
        elif ord(ch) < 32 or ord(ch) == 127:
            escaped.append("\\%03d" % ord(ch))
        else:
            escaped.append(ch)
    return '"' + "".join(escaped) + '"'


def lua(kind, p):
    name = literal(p["name"])
    if not p["name"].strip():
        raise ValueError("控件名称不能为空白")
    setup = []
    cleanup = []
    guards = []
    helpers = []
    finish = []
    if kind in ("button", "cursor"):
        if p["target"] == p["name"] or not p["target"].strip():
            raise ValueError("需要另一个同级面板作为切换目标")
        guards.append('if not parent.showCursor or not parent.disableCursorEventPassthrough then\n'
                      '    printerr("请打开容器光标并阻止点击穿透")\n    return\nend')
        helpers.append(f"""local function toggle(event)
    if not parent or not parent.alive then return end
    local panel = parent:GetChild({literal(p["target"])})
    if not panel or not panel.alive then
        printerr("找不到切换目标")
        return
    end
    local show = not panel.active or not panel.visible
    if not panel.active then panel:SetActive(true) end
    panel:SetVisible(show)
end""")
        setup += ["view.raycastTarget = true",
                  "view:AddCursorEventListener(Enum.CursorEventType.CursorClick, toggle)"]
        if kind == "button":
            setup.append("view.interactable = true")
        cleanup.append("view:RemoveCursorEventListener(Enum.CursorEventType.CursorClick, toggle)")
    elif kind in ("animation", "fullscreen"):
        setup += [f"view.animationId = {literal(p['asset'])}",
                  f"view.playSoundEffect = {literal(p['sound'])}"]
        if kind == "animation":
            finish.append("view:PlayAnimation()")
            cleanup.append("view:StopAnimation()")
        else:
            cleanup.append("view:SetVisible(false)")
    elif kind == "container":
        setup += [f"view.showCursor = {literal(p['cursor'])}",
                  f"view.disableCursorEventPassthrough = {literal(p['cursor'])}",
                  f"view.disableKeyEventPassthrough = {literal(p['blockKeys'])}",
                  f"view.isolateNavigation = {literal(p['isolate'])}"]
    elif kind == "hint":
        for field, group in (("keyboardKeyCode", "KeyboardKeyCode"), ("controllerKeyCode", "ControllerKeyCode")):
            setup.append(f"view.{field} = Enum.{group}.CraftspersonKey{literal(p['key'])}")
    elif kind == "image":
        if p["source"] not in {"StaticReference", "Item", "Equipment", "Skill", "UnitStatus",
                              "Faction", "Currency", "Prefab"}:
            raise ValueError("图像来源无效")
        setup += [f"view:SetImage(Enum.ImageSource.{p['source']}, {literal(p['asset'])})",
                  f"view.enableMask = {literal(p['mask'])}"]
    elif kind == "reference":
        setup.append(f"""if view.referencedPrefabIndex ~= {literal(p["reference"])} then
    printerr("模板编号不匹配")
    detach()
    return
end""")
        setup.append("view:SetAsLastSibling()")
    elif kind in ("scroll", "text"):
        setup += [f"view.text = {literal(p['text'])}", f"view.fontSize = {literal(p['size'])}"]
        if kind == "scroll":
            setup += [f"view.showScrollBar = {literal(p['scrollBar'])}", "view.interactable = true"]
        else:
            setup += ["view.enableOutline = true", "view.adaptiveFontSize = true"]
    elif kind == "grid":
        helpers.append("local items = {" + ", ".join(map(literal, p["items"])) + "}")
        setup += [f"view.itemPrefabIndex = {literal(p['itemPrefab'])}",
                  "view.showScrollBar = true", "view.interactable = true"]
        setup.append(f"""view:RefreshItems(#items, function(cell, index)
    if not cell or not cell.alive then return end
    local textView = cell:GetChild({literal(p["label"])})
    local value = items[1 + index - {literal(p["first"])}]
    if textView and textView.alive and value then
        textView.text = value
    else
        printerr("请检查网格首项索引和文本子控件")
    end
end)""")
    else:
        raise ValueError("不支持的 Lua 控件")

    if "prefab" in p:
        lookup = f"view = game.InstantiateClientUIControl({literal(p['prefab'])}, parent)"
        setup.insert(0, "view.name = " + name)
        cleanup.append("game.DestroyClientUIControl(view)")
    else:
        lookup = "view = parent:GetChild(" + name + ")"

    def block(lines, spaces=4):
        return indent("\n".join(lines), " " * spaces)

    reset = ""
    if cleanup:
        reset = "    if view and view.alive then\n" + block(cleanup, 8) + "\n    end\n"
    return f"""-- 绑定到包含目标控件的客户端容器。
local parent, view
{block(helpers, 0)}

local function detach()
{reset}    view, parent = nil, nil
end

function OnEnable()
    detach()
    parent = script.object
    if not parent or not parent.alive then return end
{block(guards)}
    {lookup}
    if not view or not view.alive then
        printerr("请检查控件名称与模板")
        return
    end
{block(setup)}
    view:SetActive(true)
    view:SetVisible(true)
{block(finish)}
end

function OnDisable()
    detach()
end

function OnDestroy()
    detach()
end
"""


def localize(params):
    text = params["csvText"]
    bom = text.startswith("\ufeff")
    try:
        rows = list(csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True))
    except csv.Error as exc:
        raise ValueError("CSV 格式或字段长度有误") from exc
    if not 2 <= len(rows) <= 10000:
        raise ValueError("CSV 需要表头和数据行，总行数不能超过 10000")
    columns = rows[0]
    if not columns or len(columns) != len(set(columns)) or any(len(r) != len(columns) for r in rows):
        raise ValueError("请检查表头是否重复以及各行列数是否相同")
    src, dst = params["source"], params["language"]
    if src == dst or src not in columns or dst not in columns:
        raise ValueError("请提供表头中两个不同的来源列与目标列")
    left, right = columns.index(src), columns.index(dst)
    edits = {}
    for pair in params["pairs"]:
        if set(pair) != {"text", "translation"}:
            raise ValueError("译项只接受 text 和 translation")
        phrase, value = pair["text"], pair["translation"]
        if phrase in edits:
            raise ValueError("同一原文只能指定一次译文")
        if value.replace("\ufeff", "").lstrip().startswith(("=", "+", "-", "@")):
            raise ValueError("译文不得以表格公式字符开头")
        edits[phrase] = value
    if not edits.keys() <= {r[left] for r in rows[1:]}:
        raise ValueError("有译项未出现在原文列中")
    matches = changed = 0
    for row in rows[1:]:
        if row[left] in edits:
            matches += 1
            new_text = edits[row[left]]
            changed += int(row[right] != new_text)
            row[right] = new_text
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\r\n").writerows(rows)
    output.seek(0)
    if list(csv.reader(output, strict=True)) != rows:
        raise ValueError("CSV 写入后复查失败")
    return output.getvalue().encode("utf-8-sig" if bom else "utf-8"), {
        "matchedRows": matches, "changedRows": changed, "columns": columns
    }


def render(action, params):
    if action == "ui.localize":
        return localize(params)
    return lua(action.removeprefix("ui.lua."), params).encode("utf-8"), {"language": "Lua 5.3"}
