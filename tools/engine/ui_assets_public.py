"""Clone compatible, unbound client controls from the current level only."""
from __future__ import annotations

from dataclasses import replace
import ui_ops as ui
from ui_lua_public import literal

wire = ui.g
msg = ui._msg
num = ui._int
require = ui._check
single = ui._one

# Component kinds on client controls. Names and layout data come from the request.
TYPES = {"ui.canvas": "canvas", "ui.clientGroup": "group", "ui.clientHit": "hit",
         "ui.clientText": "text", "ui.clientImage": "image", "ui.materialGroup": "group"}
SIGNATURES = {
    "canvas": (1, 2, 4, 62),
    "group": (1, 2, 4, 63, 67, 68),
    "text": (1, 2, 4, 63, 64, 67),
    "hit": (1, 2, 4, 63, 65, 67),
    "image": (1, 2, 4, 63, 67, 73, 74),
}
OPS = {key: {
    "description": "从同一关卡内已有的未绑定控件派生 " + kind +
                   "，使用 sources 指定同类来源编号。省略 parentGuid 将一并派生画布。",
    "required": ["name", "offset", "size"] + (["layers"] if key == "ui.materialGroup" else []),
    "optional": ["parentGuid", "sources"],
} for key, kind in TYPES.items()}


def _signature(control):
    blocks = wire._all(control.wrapper.children(), 505)
    return tuple(sorted(ui._num(block.children(), 501, 0) for block in blocks))


def _compatible(control, kind):
    if not control.custom or _signature(control) != SIGNATURES[kind]:
        return False
    parts = control.wrapper.children()
    if kind != "canvas":
        slot = ui._unique(ui._component(parts, 73), "客户端脚本槽")
        if single(single(slot.children(), 503).children(), 74).data:
            return False
    return set(ui._summary(control)["rects"]) == set(ui._PLATFORMS)


def _choose(nodes, sources, kind):
    selected = sources.get(kind)
    if selected is not None:
        require(selected in nodes and _compatible(nodes[selected], kind),
                f"sources.{kind} 需要同关卡、同类型、无脚本绑定的控件")
        return nodes[selected]
    for guid in sorted(nodes):
        if _compatible(nodes[guid], kind):
            return nodes[guid]
    raise ValueError(f"缺少未绑定的 {kind} 控件，请先在自己的关卡中准备同类控件")


def _fresh(source, guid, parent, name, rect=None, root=None):
    identity = msg(502, msg(11, num(501, guid)), num(501, 1), num(502, 5))
    parts = [num(501, guid), identity]
    if parent:
        parts.append(num(504, parent))
    for part in wire._all(source.wrapper.children(), 505):
        block = part.children()
        kind = ui._num(block, 501)
        if kind == 2:
            parts.append(msg(505, msg(12, ui._string(501, name)), num(501, 2), num(502, 15)))
            continue
        if kind == 62:
            require(root is not None, "画布需要新建根容器")
            block = ui._replace_path(block, [503, 73, 501], num(501, root))
        block = ui._replace_path(block, [503, 504, 4], num(4, guid))
        parts.append(msg(505, *block))
    if rect:
        parts = ui._edit_rect(parts, {k: rect[k] for k in ("offset", "size")})
    control = ui._parse_control(msg(502, *parts))
    require(control and control.name == name and not control.children, "控件创建或重命名失败")
    return control


def _insert(section, nodes, child):
    require(child.guid not in nodes and 0x40000000 < child.guid < 0x40400000, "控件编号不可用")
    require(not any(r.parent == child.parent and r.name == child.name for r in nodes.values()),
            "同一级下已经有这个控件名称")
    encoded = wire.write_varint(child.guid)
    if child.parent:
        parent = nodes[child.parent]
        parts = parent.wrapper.children()
        links = single(parts, 503, optional=True)
        if links is None:
            position = next(i for i, field in enumerate(parts) if field.number == 505)
            parts.insert(position, wire.Field(503, wire.WIRE_LENGTH, data=encoded))
        else:
            parts = ui._sub(parts, links, replace(links, data=links.data + encoded))
        updated = msg(502, *parts)
        section = ui._sub(section, parent.wrapper, updated)
        nodes[child.parent] = ui._parse_control(updated)
    else:
        roots = single(section, 501)
        section = ui._sub(section, roots, replace(roots, data=roots.data + encoded))
    last = max(i for i, field in enumerate(section) if field.number == 502)
    section.insert(last + 1, child.wrapper)
    nodes[child.guid] = child
    return section


def _rect(p):
    require(isinstance(p.get("name"), str) and p["name"].strip() and len(p["name"]) <= 32,
            "请填写不超过 32 字的控件名称")
    for key in ("offset", "size"):
        xy = ui._vector(key, p.get(key))
        require(all((1 if key == "size" else -8192) <= v <= 8192 for v in xy), "布局数值越界")


def _layers(layers):
    require(isinstance(layers, list) and 1 <= len(layers) <= 24, "需要 1 至 24 层控件")
    code = ["function OnEnable()", "    local container = script.object",
            "    if not container or not container.alive then return end"]
    for layer in layers:
        require(isinstance(layer, dict), "每个图层须为一个对象")
        _rect(layer)
        image = layer.get("kind") == "image"
        expected = {"asset"} if image else {"text", "fontSize"}
        require(layer.get("kind") in ("text", "image") and
                set(layer) == {"name", "offset", "size", "kind"} | expected,
                "图片层需要 asset，文字层需要 text 和 fontSize")
        code.append("    local item = container:GetChild(" + literal(layer["name"]) + ")")
        code.append('    if not item or not item.alive then printerr("找不到图层") return end')
        if image:
            require(type(layer["asset"]) is int and 1 <= layer["asset"] <= 2147483647, "图片编号无效")
            code.append(f"    item:SetImage(Enum.ImageSource.Item, {literal(layer['asset'])})")
        else:
            require(isinstance(layer["text"], str) and 1 <= len(layer["text"]) <= 1024 and
                    type(layer["fontSize"]) is int and 8 <= layer["fontSize"] <= 96, "文字或字号无效")
            code.extend(["    item.text = " + literal(layer["text"]),
                         "    item.fontSize = " + literal(layer["fontSize"])])
        code.extend(["    item:SetActive(true)", "    item:SetVisible(true)"])
    return "\n".join([*code, "end", ""])


def apply(data, op):
    key = op["op"]
    spec = OPS[key]
    require(set(spec["required"]) <= set(op) <= set(spec["required"] + spec["optional"] + ["op"]),
            "请按 describe 提供客户端控件参数")
    _rect(op)
    sources = op.get("sources", {})
    require(isinstance(sources, dict) and set(sources) <= SIGNATURES.keys() and
            all(type(v) is int and v > 0 for v in sources.values()), "sources 需要按类型提供控件编号")
    root, section, original = ui._tree(data)
    require(original and not wire._all(root, 42), "需要超限模式的界面布局")
    require(any(r.name == "ClientUIRootHierarchyRoot" and not r.parent for r in original.values()),
            "请先在编辑器中创建客户端层次")
    nodes = dict(original)
    parent = op.get("parentGuid")
    require(parent is None or type(parent) is int and parent in nodes, "目标父级控件不存在")
    chosen = {}
    expected = {}
    view = {"type": key, "sources": chosen, "mapped": False}

    def add(kind, parent_id, name, rect=None, canvas_root=None):
        nonlocal section
        source = _choose(original, sources, kind)
        chosen[kind] = source.guid
        control = _fresh(source, max(nodes) + 1, parent_id, name, rect, canvas_root)
        section = _insert(section, nodes, control)
        expected[control.guid] = (kind, rect)
        return control.guid

    if key == "ui.canvas" or parent is None:
        layouts = [r for r in nodes.values() if r.layout and not r.parent and parent in (None, r.guid)]
        layout = ui._unique(layouts, "目标界面布局")
        title = op["name"] if key == "ui.canvas" else f"Canvas_{max(nodes) + 1}"
        canvas = add("canvas", layout.guid, title, op if key == "ui.canvas" else None, max(nodes) + 2)
        parent = add("group", 0, f"Root_{canvas}")
        view.update(canvasGuid=canvas, rootGuid=parent)
    if key == "ui.canvas":
        guid = view["canvasGuid"]
    else:
        require(ui._component(nodes[parent].wrapper.children(), 78), "目标父级须是画布根或容器")
        guid = add(TYPES[key], parent, op["name"], op)
    if key == "ui.materialGroup":
        view["clientScript"] = _layers(op["layers"])
        view["layerGuids"] = [add(row["kind"], guid, row["name"], row) for row in op["layers"]]
        view["registeredInEditorLibrary"] = False

    updated = ui._sub(root, single(root, 9), msg(9, *section))
    result = wire.encode_container(wire.Container(wire.SUBTYPE_LEVEL, wire.encode_fields(updated)))
    saved = ui._tree(result)[2]
    require(set(saved) == set(nodes), "写入后控件表不一致")
    for ident, (kind, rect) in expected.items():
        ctrl = saved[ident]
        require(_compatible(ctrl, kind) and ctrl.name == nodes[ident].name, "新控件回读失败")
        if rect:
            rects = ui._summary(ctrl)["rects"]
            for field in ("offset", "size"):
                require(all(box[field] == ui._vector(field, rect[field]) for box in rects.values()),
                        "平台布局回读失败")
    if "canvasGuid" in view:
        control = saved[view["canvasGuid"]]
        link = ui._unique(ui._component(control.wrapper.children(), 72), "画布绑定")
        target = single(single(link.children(), 503).children(), 73)
        require(ui._num(target.children(), 501) == view["rootGuid"], "画布引用回读失败")
    if "layerGuids" in view:
        require(list(saved[guid].children) == view["layerGuids"], "图层顺序回读失败")
    summary = ui._summary(saved[guid])
    summary.update(view)
    return result, summary
