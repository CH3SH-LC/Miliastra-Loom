# 千星织机 · Miliastra Loom

**原神千星奇域 AI 关卡工坊**

把一句话，织成能玩的奇域。

> 我想把桥上的石板变成琴键。走过这座桥，就能弹一首曲子。
>
> 那两个人从桥的两头一起走，能不能合奏？

有了想法，就可以开口。你准备一份自己的超限关卡副本，把想做的玩法告诉 AI。千星织机让 AI 查阅千星奇域知识库，找出需要的物件和节点，再用脚本把支持的改动写进新副本。你在编辑器里试玩，听听琴声会不会慢半拍，再告诉 AI 下一版想改什么。

第一次做关卡，可以从 [DSH 专用预设](dsh/README.md)入手。使用其他 AI 助手，见[如何交给助手](#交给-ai-助手)。上面的琴桥是一则创意示例。具体能实现到哪一步，取决于副本里已有的资源和[接口支持范围](#接口能做什么)。

直接阅读资料无需 Python。目录查询和制作脚本使用 Python 3.11 或更高版本的标准库，推荐 3.12 或更新版本。若只用 `knowledge/index.py` 检索指南，Python 3.10 即可。

[查看知识库](knowledge/INDEX.md) · [制作工作方式](workflow/README.md) · [脚本指南](tools/README.md) · [DSH 插件](dsh/README.md) · [版本说明](CHANGELOG.md)

本版聚焦超限模式。知识库有 114 篇指南和 [40 个排错场景](knowledge/CONFLICTS.md)。从[功能目录](catalog/README.md)可以查询 152 个功能章节、110 组枚举和 801 个节点定义。

## 选择下载

| 你想做什么 | 获取方式 | 从哪里开始 |
|---|---|---|
| 查询并修改自己的关卡副本，或参与开发 | [完整项目](https://github.com/CH3SH-LC/Miliastra-Loom/releases/tag/v1.0.0) | 解压 `Miliastra-Toolkit-1.0.0.zip`，在根目录运行下方命令 |
| 离线查资料、节点和参数 | [独立知识库](https://github.com/CH3SH-LC/Miliastra-Loom/releases/tag/knowledge-v1.0.0) | 打开 `knowledge/INDEX.md` 或运行 `qx.py` |
| 把需求交给助手或团队 | [独立工作方式](https://github.com/CH3SH-LC/Miliastra-Loom/releases/tag/workflow-v1.0.0) | 打开包内 `README.md`，复制需求卡和委托词 |
| 在 DSH 中使用专用智能体 | [DSH 插件与预设](https://github.com/CH3SH-LC/Miliastra-Loom/releases/tag/dsh-v1.0.0) | 按[安装说明](dsh/README.md)选择「千星奇域」预设 |

项目原名 Miliastra Toolkit。v1.0.0 的下载文件和 DSH 安装包沿用原名。独立发布页下方的 GitHub 自动源码链接都指向同一份仓库。只想安装某个组件时，选择名称含该组件的附件。下载后可对照同一版本提供的 SHA-256 核验文件。

## 五分钟上手

在解压后的工具箱根目录运行。第一条检查目录完整性，后面几条只读查询。

```sh
python -I -S -B -X utf8 qx.py check
python -I -S -B -X utf8 qx.py find "玩家靠近物件后选择交互" --limit 3
python -I -S -B -X utf8 qx.py describe entity.options
python -I -S -B -X utf8 qx.py describe 307:20000
```

以“靠近物件才能选择交互”为例。先确认哪些物件支持选项，再查谁接收选中事件、哪个输入代表选择结果。给具体功能接上反馈，并单独考虑玩家走远后，旧的文字或界面是否该消失。

- **检索**。一句话有多个要求时，把触发条件、目标、动作和异常分开搜索。只看第一条候选容易遗漏版本限制。
- **核对变体**。节点键由定义编号和图种组成。例如 `307:20000` 指服务端图中的对应定义。名称相近的节点可能有不同输入。
- **判断能否执行**。从根目录 `qx.py describe` 的动作详情读取 `entrypoint`。脚本调用前再核对输入、依赖与可用资源。

## 接口能做什么

多个章节会引用同一动作。下表分别列出 212 个不同的动作名和它们在章节中的 265 个入口。同一动作只计算一次能力。

| 入口 | 动作名 | 章节引用 | 需要什么 |
|---|---:|---:|---|
| [修改副本](tools/README.md) · `call` | 188 | 241 | `tools/qx.py`、自己的超限关卡副本及操作所需的结构 |
| [生成文本](tools/UI.md) · `export` | 12 | 12 | `tools/qx.py`、控件参数或待翻译的 CSV 内容。可生成 11 类 Lua 脚本和 1 类翻译表 |
| [只读查询与计算](tools/REFERENCE.md) · `reference` | 12 | 12 | `tools/reference.py`。5 项只需参数，4 项要自备 JSON 资料，3 项需自己的关卡副本 |

**自己的资源从哪里来**　有些操作会复用本关已有的结构。请先在副本中准备合适的模板，再用 `inspect` 确认候选。参见[材料、技能与造物原型](tools/PROTOTYPES.md)、[客户端控件](tools/UI.md)和[物件、角色及操控图原型](tools/EXTRA.md)。模板、角色模型和游戏资产均需自备。Lua 需要在编辑器里配置绑定，CSV 也要自行导入。

**哪些副本能用**　不同操作会检查不同的内部标记和结构。例如 `tools/PROTOTYPES.md` 中的 11 个动作只支持带 `7.2.*` 标记的超限副本，部分节点使用 `7.3` 版本约定。不能据此推断整个工具箱兼容某一版本的全部功能。遇到版本不符时，请保留原件，不要改写标记来绕过检查。

**节点如何计算**　同一个定义在不同图种里各有一份端口说明。共 915 个变体，其中服务端 502 个、过滤器 114 个、角色技能 190 个、造物决策 109 个。另有 3 个专用入口或返回点单列。符号、信号和外部引用仍需对应本关资源，部分节点须在编辑器中绑定。离线编译或读回成功不能证明节点在实际游玩时按预期执行。

完整项目可用以下命令检查动作说明和节点定义。默认只检查登记，提供自己的副本后可按[脚本指南](tools/README.md)追加逐个节点的预演。

```sh
python -I -S -B -X utf8 tools/check_sdk.py
```

## 修改副本

使用完整项目或从插件初始化的独立工作区。先读[脚本指南](tools/README.md)，确认模式、版本及支持范围。请用有权处理的完整关卡副本，保留原件在工作区外。

1. 在根目录下创建 `workspace/`。放入自己的副本 `workspace/in.gil`。路径使用相对项目根目录的正斜杠形式。
2. 将以下内容保存为 UTF-8 文件 `workspace/inspect.json`。

```json
{"op":"inspect","base":"workspace/in.gil"}
```

3. 运行只读检查。

```sh
python -I -S -B -X utf8 tools/qx.py --file workspace/inspect.json
```

4. 查看响应中的输入身份、结构和摘要。按脚本指南选取支持的操作，先省略 `out` 预演，再把 `result.baseSha256` 原样填入请求顶层的 `baseSha256` 并给出未使用的输出路径 `out`。另存后对新文件再次调用 `inspect`，核对目标和不应改变的部分。

恢复技能草稿 `skill.recoverDraft` 需要同一关卡的当前副本和旧版副本。单独执行该操作，预演时也要提供当前副本的 `baseSha256`、旧版的 `params.sourceFile` 和 `params.sourceSha256`。

**交付边界**　另存一个文件、出现在编辑器列表、编辑器重新打开并保存、玩家触发预期行为是不同的检查。项目不附带玩家存档、游戏资产或真实关卡。文件工具不会替你安装或发布关卡。

## 交给 AI 助手

可把下面的话连同你的具体要求交给能读取本项目的助手。使用 DSH 时，按[插件说明](dsh/README.md)启用专用预设。

使用 Node.js 22 或更高版本，在插件目录版解压后的根目录运行 `node new-project.mjs ../MyLevel`，或在完整项目根目录运行 `node dsh/new-project.mjs ../MyLevel`，即可用已登记的资源创建新工作区。选择尚未占用的目标目录，进入它再准备 `workspace/` 下的关卡副本。安装目录只用来提供插件资源。

> 请依据随附的千星奇域知识库，自行查找合适的方法、输入、限制和容易出错的地方。先说明哪些能做，哪些需要实际验证。我授权修改副本时，请保留原件，另存并重新读取结果。只报告你确实核对过的效果。

多人协作可直接使用[需求卡](workflow/templates/brief.md)、[变更单](workflow/templates/change.md)和[验收单](workflow/templates/review.md)。给助手开放本地目录前，请阅读[使用边界与隐私](SECURITY.md)。

## 维护与许可

[贡献说明](CONTRIBUTING.md) · [构建发行包](packaging/README.md) · [MIT 许可](LICENSE)

这是独立社区项目，与游戏或 DSH 发行方无隶属关系。MIT 许可适用于本项目原创代码和文档。游戏名称和商标、官方资源、用户输入的关卡或素材、第三方软件均由各自权利人管理，不在该许可授予的范围内。
