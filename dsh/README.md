# 千星奇域 · DSH 专用预设

在 DSH 新建会话时选择 **千星奇域**，直接描述玩家会遇到的情景。预设 `miliastra` 可检索中文知识、查节点输入输出、核对编辑操作。安装后它作为独立选项出现。其他预设和默认选择保持原样。

本包适配带插件管理和 Agent 预设的 DeepSeek Harness。依据 DSH Desktop `0.3.0-rc.3` 的原生加载器和工具注册器进行离线检查。插件提供中文和英文的展示信息，预设与资料以简体中文为主。其他版本、桌面界面效果及实际游玩需单独验证。

## 安装与试用

1. 从同一版发行页下载 `dsh-miliastra-1.0.0.zip`，与发行页校验值比对后解压。确认 `dsh-miliastra` 目录中同时有 `package.json`、`cordis.patch.yml` 和 `resources/`。另有内容相同的 `.tgz` 可直接交给 DSH 安装，任选一种安装来源。
2. 使用 DSH 当前配置的插件管理功能安装本地包。也可在能调用 `plugin_manager` 的会话中发送下方请求，替换文件位置后通过 DSH 的常规审批。选择目录安装时请保留原目录，移动它可能使链接失效。
3. 在插件列表确认 **千星奇域** 已启用。若状态为 `restart-required`，重启后检查。若为 `failed`，检查版本与解压完整性。若为 `overridden`，检查更高优先级配置。安装记录与运行状态应分别确认。
4. 新建会话，在 Agent 预设中选 **千星奇域**，发送试用问题。无需先准备游戏文件。

> 请用 plugin_manager 的 install_bundle 安装我提供的本地插件。target 使用「解压后 dsh-miliastra 目录的绝对路径」或「对应 tgz 文件的绝对路径」。请报告启用状态和警告，不要改默认预设。

> 玩家靠近一件物品后，想点一下再打开商店。请查随包知识库，告诉我需要准备什么，再解释如何避免重复触发。先不要写文件。

回答应能给出依据，解释交互入口、触发条件、对象和异常分支。若缺少工具，请检查当前会话选中的预设、插件激活状态和资料完整性。

| 专用工具 | 用途 |
| --- | --- |
| `miliastra_find` | 用玩法或症状检索指南、节点及操作候选，可按图种过滤节点 |
| `miliastra_read` | 读取命中条目、工作流程、检查清单与工具说明 |
| `miliastra_describe` | 查具体图种的端口、章节、枚举或动作参数 |

阅读和详情工具返回的 `next` 非空时，将它作为 `offset` 续读。查询命中的完整 `key` 后，先看 `route.guides` 中的手册，核对 `schema.required`、组合条件和本地脚本的支持范围。

| `entrypoint` | 使用方法 |
| --- | --- |
| `call` | 通过 `tools/qx.py` 处理关卡副本，传 `op=call`、`key`、`params` 和 `base`。核对 `tools/PROTOTYPES.md` 与 `tools/EXTRA.md` 中的原型和引用条件。 |
| `export` | 通过 `tools/qx.py` 生成 Lua 或 CSV，传 `op=export`、`action` 和 `params`，不传 `base`。参见 `tools/UI.md`。 |
| `reference` | 通过 `tools/reference.py` 只读计算或查询，按 `tools/REFERENCE.md` 传 `key`、`params` 和所需的 `catalog` 或 `base`，不传 `op`、`out`。 |
| `manual` | 说明编辑器中的操作与核对方法，不调用执行器。遇到未知入口时也按此处理。 |

请求里的 `key` 或 `action` 请填写动作名。目录里的章节前缀用于区分检索结果。控件布局可能需要关卡副本，只有标为 `export` 的文本生成器才走导出流程。

## 在独立项目制作

检索由插件自带的只读工具完成。初始化与自检使用 Node.js 22 或更新版本，制作使用 Python 3.11+（推荐 3.12+）。两者均使用标准库。无需进入 DSH 安装目录、手改配置或给插件目录写入权限。

**从插件 ZIP 开始**，在解压后的 `dsh-miliastra` 目录运行以下命令。只用 `.tgz` 的用户也可以另行解压它，在其中的 `package` 目录运行相同命令。

```sh
node check.mjs
node new-project.mjs ../MyLevel
```

**从完整源码开始**，在仓库根运行以下命令。安装插件时仍使用发行包或从完整源码构建的插件包。单独复制源码中的 `dsh/` 会缺少随包资料。

```sh
node dsh/check.mjs
node dsh/new-project.mjs ../MyLevel
```

自检会比对随包清单、遍历条目和目录、检查工具输入与拒绝路径。它不启动 DSH。初始化命令只复制清单中校验通过的知识、流程、目录、脚本和许可，并创建空的 `workspace/`。目标必须位于发行包或仓库外，父目录已存在，目标目录尚未创建。可将 `../MyLevel` 替换为自己的新目录。若遇到权限错误，请选自己有写权限的普通目录。

之后把 **MyLevel** 作为 DSH 工作区。在这个目录下，`qx.py` 用于查资料，`tools/qx.py` 用于查询执行能力、预演和处理文件。下面的命令可在 PowerShell 或 Bash 中运行。

```sh
python -I -S -B -X utf8 qx.py find "玩家靠近物件后选择交互"
python -I -S -B -X utf8 qx.py describe 307:20000
```

在 PowerShell 查询实际可执行的操作。

```powershell
'{"op":"list"}' | python -I -S -B -X utf8 tools/qx.py
```

在 Bash 做同样的查询。

```sh
python -I -S -B -X utf8 tools/qx.py --json '{"op":"list"}'
```

仅将自己有权处理的超限模式关卡**副本**放入 `MyLevel/workspace/`。不要把存档放进插件目录，也不要选游戏存档目录作为项目。输入和输出路径相对于 MyLevel，统一使用正斜杠。制作关卡时先按 `tools/README.md` 检查副本，省略 `out` 预演，再用核对过的 `baseSha256` 与全新输出路径写入。关卡动作与文本导出以 `tools/qx.py` 的 `list` 和实际参数检查为准。输出需重新读回，分开记录离线检查和游玩验证。

## 权限与卸载

本插件通过 DSH 的 bundle 机制注册独立预设。随包查询工具只读内部资料。预设还启用 DSH 原生的文件与命令工具，沿用当前沙箱和审批设置。指令本身不能替代权限隔离。模型服务可能接收会话和工具结果，请按使用环境的隐私要求选择要分享的内容。不要在工作区放密钥或无关的私人文件。

卸载前切到其他预设，在插件管理中停用并移除 `dsh-miliastra`。也可通过 `plugin_manager` 先用 `list_bundles` 核对名称，再用 `remove_bundle` 移除。按返回状态决定是否重启。独立创建的项目由用户保管，卸载不会清理它们。

本项目原创代码和文档使用 MIT 许可证，详见发行包中的 `LICENSE`。DSH、Python、Node.js 和游戏客户端需另行准备。
