# 千星奇域知识库

本包可以单独使用。阅读文档只需 Markdown 阅读器或文本编辑器。根目录 `qx.py` 需 Python 3.11 或更高版本，使用标准库，不需要连接游戏或安装插件。仅查询指南时，Python 3.10 也可运行 `knowledge/index.py`。

本版含 114 篇指南、40 个排错场景、152 个功能章节和 110 组枚举。801 个节点定义对应 915 个图种变体，其中有 502 个服务端变体。由于同一动作可在多个章节出现，265 个章节入口实际对应 212 个不同的动作名。

## 从玩法描述找到操作

打开 `knowledge/INDEX.md`，按想做的事选择主题。已有报错或效果不对时，先看 `knowledge/CONFLICTS.md`。要用程序查询，在解压后的根目录运行以下命令。

```sh
python -I -S -B -X utf8 qx.py check
python -I -S -B -X utf8 qx.py find "玩家靠近物件后选择交互" --limit 3
python -I -S -B -X utf8 qx.py describe entity.options
python -I -S -B -X utf8 qx.py describe 307:20000
```

检索结果是候选。先核对图种、版本和宿主，再看输入、约束与失败条件。没有找到合适结果时，把对象、动作、现象分开查询，或在 `knowledge/` 中检索关键词。

如果只需要指南和排错建议，在本包根目录也可以这样查。

```sh
python -I -S -B -X utf8 knowledge/index.py find "商店无法打开" --limit 3
```

## 包含的内容

| 文件或目录 | 用途 |
|---|---|
| `knowledge/` | 主题导航、条目、反例及机器索引 |
| `catalog/` | 节点、章节、动作和枚举的结构化目录 |
| `qx.py` | 只读检索与参数查询 |
| `SECURITY.md` | 资料边界与隐私 |
| `LICENSE` | 适用于本项目原创部分的许可 |

动作详情中的 `entrypoint` 说明在同版完整项目中该如何处理。可先阅读 `catalog/README.md` 学习参数校验，再判断要准备哪些资源。

- `call` 的 188 个动作可对关卡副本预演或另存，某些操作还要有可用的同关原型、控件或旧版副本。操作之间的副本版本要求可能不同。
- `export` 的 12 个动作生成 Lua 或 CSV，后续映射和导入需在编辑器中进行。
- `reference` 的 12 个动作用于只读查询或计算，部分项目需要自备 JSON 或关卡副本。

本包不含执行脚本和游戏资产。需要实际制作或计算时，请选择[完整工具包](https://github.com/CH3SH-LC/Miliastra-Toolkit/releases/tag/v1.0.0)，并先核对可执行列表。

本项目与游戏发行方无隶属关系。游戏及第三方商标、资源、用户持有的关卡文件和第三方软件均不在本项目的 MIT 授权范围内。
