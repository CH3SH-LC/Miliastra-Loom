# 客户端控件、Lua 和翻译表

本页命令在完整发行包根目录运行。使用自己的素材、布局和关卡副本。先创建 `workspace` 目录，把一份请求保存为 UTF-8 编码的 `workspace/request.json`。

```sh
python -I -S -B -X utf8 tools/qx.py --file workspace/request.json
```

每次运行处理一个 JSON 对象。`{"op":"list"}` 的 `actions` 列出关卡操作，`exports` 列出文本生成器。用 `{"op":"describe","action":"ui.lua.text"}` 查询生成器的参数与限制。

## 导出文本

这个请求会生成一份 Lua 5.3 脚本。省略 `out` 时返回文本，指定后写入未占用的新文件。不会运行、安装或上传脚本。

```json
{
  "op": "export",
  "action": "ui.lua.text",
  "params": {"name": "说明栏", "text": "请选择方向", "size": 24},
  "out": "workspace/instructions.lua"
}
```

在编辑器内将脚本映射到目标控件的父容器并激活。默认通过 `name` 查找子控件。若传入 `prefab`，脚本启用时从对应模板创建控件，停用或销毁时释放自己创建的控件。请核对模板编号、控件类型和层次。表中列出 `name` 以外的必填参数。

| 操作 | 额外参数 | 需要核对 |
| --- | --- | --- |
| `ui.lua.text` | `text`、`size` | 普通文本和字号 |
| `ui.lua.scroll` | `text`、`size`、`scrollBar` | 滚动文本区域及滚动条 |
| `ui.lua.hint` | `key` | 键位编号 1 至 8 |
| `ui.lua.image` | `source`、`asset`、`mask` | 图片来源枚举、资源编号和遮罩 |
| `ui.lua.animation` | `asset`、`sound` | 动画与音效开关 |
| `ui.lua.fullscreen` | `asset`、`sound` | 全屏播放控件和可见状态 |
| `ui.lua.container` | `cursor`、`blockKeys`、`isolate` | 光标、按键穿透和导航隔离 |
| `ui.lua.button` | `target` | 按钮切换同级面板，启用光标并阻止点击穿透 |
| `ui.lua.cursor` | `target` | 热区切换同级面板，检查遮挡 |
| `ui.lua.reference` | `reference` | 目标模板编号与同级顺序 |
| `ui.lua.grid` | `itemPrefab`、`label`、`items`、`first` | 单元模板、文字子控件、列表和起始编号 0 或 1 |

## 翻译已有 CSV

```json
{
  "op": "export",
  "action": "ui.localize",
  "params": {
    "csvText": "简体中文,English\r\n方向,\r\n",
    "source": "简体中文",
    "language": "English",
    "pairs": [{"text": "方向", "translation": "Direction"}]
  },
  "out": "workspace/translated.csv"
}
```

用自己的可信文件内容替换 `csvText`。工具按原文精确匹配全部同名行，保留未匹配的字段和 UTF-8 字节顺序标记，输出 CRLF 换行。表头、列数、原文与译文前缀异常时会拒绝操作。已有单元格内容会原样保留，在表格软件中打开外来数据前请自行检查公式。请另行在编辑器中配置语言并检查导入结果。

## 从自己关卡的控件派生

`ui.canvas`、`ui.clientGroup`、`ui.clientText`、`ui.clientHit`、`ui.clientImage` 和 `ui.materialGroup` 使用 `op=call`。基准文件需要有客户端界面层次和同类、未绑定脚本、具备四端布局的控件。工具仅在该文件中选择来源，保留来源控件的外观与部分配置。准备专用的干净模板并在调用前确认名称和绑定。

先使用 `inspect` 检查自己的关卡。下面的示例中 `name`、`offset`、`size` 都是占位值。省略 `parentGuid` 时，需要唯一的目标界面布局和可用的画布、容器来源。写出目标必须是新文件。

```json
{
  "op": "call",
  "action": "ui.clientText",
  "base": "workspace/input.gil",
  "out": "workspace/with-label.gil",
  "params": {"name": "说明栏", "offset": [0, 80], "size": [320, 60]}
}
```

- 给 `ui.canvas` 指定 `parentGuid` 时填目标布局编号。给其他动作指定时填现有画布根或容器编号。
- 用 `sources` 对象指定同关卡中的来源，字段可选 `canvas`、`group`、`text`、`hit`、`image`。缺省时按编号从小到大寻找兼容控件。请检查返回结果中选用的来源。
- `ui.materialGroup` 还需要有序的 `layers`。每一层都要给出 `name`、`kind`、`offset`、`size`。`image` 层增加 `asset`，`text` 层增加 `text` 和 `fontSize`。把返回的 `clientScript` 内容保存为 Lua 并映射到新容器，才会在启用时设置图片和文字。
- 文件回读可以检查层级、控件编号和四端布局。编辑器导入、脚本映射、点击响应、资源可见性和实际播放效果需另行验证。

