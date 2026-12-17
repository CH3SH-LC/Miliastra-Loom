# 离线功能目录

从发行包根目录运行 `qx.py`。需要 Python 3.11 或更新版本，查询和参数检查仅用标准库。命令输出 UTF-8 JSON。

```sh
python -I -S -B -X utf8 qx.py check
python -I -S -B -X utf8 qx.py find "玩家靠近物件后选择交互" --limit 3
python -I -S -B -X utf8 qx.py describe entity.options
python -I -S -B -X utf8 qx.py describe 307:20000
python -I -S -B -X utf8 qx.py describe enum:1
python -I -S -B -X utf8 qx.py list nodes --graph-kind 20000 --offset 0 --limit 10
```

## 从需求查到端口

1. 先看 `find` 的 `entries`，按 `path` 打开知识条目。再从 `actions` 选设置动作，从 `nodes` 选逻辑节点。搜索按中文短语、名称和关联编号排序，候选顺序仅供参考。
2. 例如 `entity.options` 为已有动态物件增加选项。检查 `schema.required` 中的 `entityId`、`labels`，并阅读 `notes`。如条目提供 `exampleParams`，请将占位值换成自己关卡中的值。
3. 在同一物件的服务端图上监听 `307:20000`。用数据输出 2 读取从 1 开始的选项序号，用数据输出 3 确认选择者。分别检查执行线、数据线和宿主绑定。
4. 将参数对象单独交给 `validate`。该命令从标准输入或 `--params` 读取一份 JSON。比如先把下面的内容保存成 UTF-8 编码的 `params.json`。

```json
{"entityId":1,"labels":["查看说明","离开"]}
```

在 Bash 或 Windows 命令提示符中运行以下命令。

```sh
python -I -S -B -X utf8 qx.py validate entity.options < params.json
```

在 PowerShell 中可这样读入 UTF-8 文件。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content -LiteralPath ./params.json -Raw -Encoding UTF8 | python -I -S -B -X utf8 qx.py validate entity.options
```

`validate` 检查已声明的类型、必填项、枚举、长度、数量、数值范围和组合条件。通过后仍需核对实体是否存在、名称是否可用、资源归属和具体运行条件。实际 SDK 可能对单位、字符串编码和对象组合提出更严格的约束。

## 如何理解覆盖数

| 文件 | 范围与定位方式 |
| --- | --- |
| `chapters.json` | 152 个功能章节。以 `key` 定位，`actions` 给出动作名。 |
| `actions.json` | 265 个入口，合并重复的章节引用后有 212 个动作名。可按动作名或完整 `key` 查询。同名动作共享参数结构。 |
| `nodes.json` | 801 个定义对应 915 个图种变体。键由定义编号和图种组成，例如 `307:20000`。 |
| `entries.json` | 3 个专用入口或返回点，单独列在 `boundaries`。 |
| `enums.json` | 110 组枚举。根据端口的 `enumGroup` 查对应的 `id` 和 `options`。 |
| `intents.json` | 将用户表述关联到动作名和节点定义号。可扩充同义词后运行 `check`。 |

服务端图 `20000` 有 502 项，过滤器 `20001` 有 114 项，技能图 `20002` 有 190 项，造物决策图 `20007` 有 109 项。请按目标图种取端口，同名节点的输入输出可能不同。

- `execInputs` 与 `execOutputs` 表示执行端口，`valueInputs` 与 `valueOutputs` 表示数据端口。各自的 `index` 从 0 起。实例编号与定义编号分别管理。
- `undeterminedPorts` 保留方向或绑定尚待确认的端口。使用动态信号等能力时先确认外部声明。不要把这些端口直接接到普通数据输入上。
- `guidance` 描述已知输入来源和限制。遇到 `mustAdapt` 时检查目标实例、编号、名称和常量，遇到 `editorBinding` 时核对编辑器绑定。带有 `semanticBasis: inferred` 的语义还需以实例核对。
## 根据入口选择脚本

独立知识包只提供查询和参数校验。使用完整发行包时，先查动作详情里的 `entrypoint`。同一动作出现在多个章节时检查 `chapters`，可把完整 `key` 交给 `describe` 精确定位。

| `entrypoint` | 完整发行包中的脚本 | 操作范围 |
| --- | --- | --- |
| `call` | `tools/qx.py`，阅读 `tools/README.md` | `sdkCall` 为真。用自己的关卡副本预编或写出新副本。 |
| `export` | `tools/qx.py`，阅读 `tools/UI.md` | `sdkExport` 为真。生成 Lua 或翻译表，需要自行完成编辑器映射或导入。 |
| `reference` | `tools/reference.py`，阅读 `tools/REFERENCE.md` | 只读检查、计算或查询自备资料。 |

调用前请查看 SDK 的 `list` 和 `describe`。部分操作需要本关已有的同类原型或源图，先运行 `inspect` 再填来源字段。恢复草稿需要同一关卡的另一版副本及其摘要，只允许单独执行。读回文件和运行游戏分别验证，两者都要记录实际检查范围。

`list` 还接受 `actions`、`chapters`、`enums`、`knowledge` 和 `boundaries`。使用 `--offset` 与 `--limit` 翻页。校验失败时请检查本地目录结构与版本，避免混合不同版本的文件。
