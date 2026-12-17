# 千星奇域离线 SDK

SDK 使用 Python 3.11 或更高版本的标准库。请完整保留项目中的 tools、catalog 与根目录 qx.py。只处理你有权编辑的独立关卡副本。请先用编辑器导出文件，在项目根目录手动建立 `workspace/`，把副本放在里面。请勿将此目录指向游戏安装目录、同步目录或存档目录。

## 先查询，再预编

在解压后的项目根目录运行以下命令。将每个请求单独保存到 UTF-8 文本文件 workspace/request.json，再执行命令。也可以通过标准输入或 `--json` 传一个 JSON 对象。

```sh
python -I -S -B -X utf8 tools/qx.py --file workspace/request.json
```

先查询当前版本的可执行清单。actions 是 188 个可调用动作，nodes 是 915 个节点变体，exports 是 12 个独立导出功能。另有 12 个离线查询与检查动作由 reference.py 提供。可执行清单表示脚本包含实现，每个动作还有版本、宿主、参数与素材方面的先决条件。

```json
{"op":"list"}
```

查看关卡名称、实体、图号、挂载预算和摘要。实体与图默认列出前 50 条，可选 offset 和 limit 分页。回执可能包含你的关卡设计和资源编号，请保留在本地。

```json
{"op":"inspect","base":"workspace/in.gil"}
```

运行一个改名预编。未指定 out 时，SDK 只在临时目录编码、读回和检查结构，随后清理临时文件。

```json
{"op":"call","base":"workspace/in.gil","key":"level.rename","params":{"name":"新关卡"}}
```

需要保存时，请在相同请求的顶层加入 baseSha256 和 out。baseSha256 必须是本次 inspect 给出的 result.baseSha256。out 可填 workspace/result.gil，父目录须已存在，目标文件须不存在。原文件在编译中变化、目标已存在或任一步读回失败都会停止写出。请重新 inspect 新文件并在编辑器中复核。文件路径统一使用相对项目根目录的正斜线路径。

## 节点图

查询节点的输入、别名、可配置常量、写出前需要替换的参数和已知限制。

```json
{"op":"describe","key":"1:20000"}
```

以下请求把“打印字符串”节点编译成独立图。只创建图不会主动触发。需要运行时，还须正确接入事件与宿主。

```json
{"op":"call","base":"workspace/in.gil","key":"1:20000","params":{"name":"消息","inputs":{"字符串":"已就绪"}}}
```

节点键由定义编号、冒号和图种组成。图种 20000 表示服务端，20001、20002 和 20007 对应过滤器图、角色技能图和造物决策图。inputs 用端口名或从 0 起的端口号。sets 用节点序号和端口号，例如 1.0 表示第 1 个节点的第 0 个输入。数据连线请使用 graph。预编可使用占位值，写出前请按 requiredForOutput 配置所有引用和结构，存在示意值 1 时必须先核对本关资源。不要把示例编号直接用于项目。

```json
{"op":"describe","key":"graph"}
```

```json
{
  "op":"graph",
  "base":"workspace/in.gil",
  "params":{
    "name":"记录变量名",
    "nodes":[
      {"id":"事件","def":"自定义变量变化时","outputs":{"3":"int","4":"int"}},
      {"id":"日志","def":"打印字符串"}
    ],
    "edges":[
      {"from":["事件",0],"to":["日志",0]},
      {"kind":"data","from":["事件","变量名"],"to":["日志","字符串"]}
    ]
  }
}
```

写出后使用 inspect_graph 读取具体节点和连线。请将下面的 graphId 换成回执提供的图号，或使用 inspect 列出的实际图号。

```json
{"op":"inspect_graph","base":"workspace/result.gil","graphId":1}
```

## 多步编译

batch 按顺序执行动作。每步的 op 为 list 返回的 actions 中的一个动作名，参数与 op 放在同一级。批处理支持动作，单节点变体和 skill.recoverDraft 请单独使用 call。后续步骤可以读取前一步的变更，所有步骤均通过才会写出。

```json
{"op":"batch","base":"workspace/in.gil","steps":[{"op":"level.rename","name":"第一关"}]}
```

## 其他入口和自备原型

- [UI.md](UI.md) 介绍客户端控件、Lua 和翻译表导出。导出请使用 export。
- [REFERENCE.md](REFERENCE.md) 介绍本地数据校验、几何检查和只读查询。使用 tools/reference.py。
- [PROTOTYPES.md](PROTOTYPES.md) 说明如何在同一副本内选取道具、造物、装备、技能和巡逻原型。
- [EXTRA.md](EXTRA.md) 说明操控图、投射物、体型与动作、静态物件和白盒的原型限制。
- 同一动作可能列在多个章节。call 和 describe 可传动作名，或传目录中存在的完整章节键。不存在的章节与动作组合会被拒绝。

**跟随组件**　follower.lesson 需要 7.2 超限关卡副本，跟随物件须为未带跟随组件的动态物件。inspect 返回 followerSources，列出本关可复用的完整跟随组件。存在多个不同配置时须在 params 指定 sourceEntityId。offset 是随目标移动的本地坐标偏移，graphId 应未占用。没有可用原型时请先在编辑器中创建一个。

**恢复空技能草稿**　skill.recoverDraft 仅允许单次 call。请先对当前、旧版两份独立副本分别 inspect。顶层 base、baseSha256 指向当前副本，params.sourceFile、params.sourceSha256 指向同一关卡的旧副本。params.id 必须对应尚未在当前副本中占用的空技能。仅接受相同格式版本、有效且一致的关卡标识和无外部动作依赖的空白设置。错误摘要、源文件和当前文件相同、来源属于不同关卡或目标编号已被使用都会被拒绝。输出仍须使用第三个未占用的文件名。

**战斗组件**　combat.navigation 和 combat.marker 要求 importComponent 为 false。请先在本关配置导航或标记组件。输入编号的存在、资源兼容性和运行表现仍需在编辑器核验。

## 离线自检

检查当前包内所有动作和节点说明。第二条还会对自备的超限副本逐项编译并读回，只输出不含关卡标识的检查结果。每个节点都从原始输入重新开始，可能需要数分钟。副本中已有的信号、结构体、挂图预算或缺少适配实体都可能使个别配方无法通过。可用失败项的 key 单独 describe 和 call 并根据错误信息适配。检查不会启动编辑器。

```sh
python -I -S -B -X utf8 tools/check_sdk.py
python -I -S -B -X utf8 tools/check_sdk.py --base workspace/in.gil
```

引擎目录内的 specifications 和 pins 描述端口与存储类型，types 和 selectors 给出类型映射与可选值，extensions 给出特殊节点的字段和等价关系，recipes 保存参数化的图构建步骤。actions 只保留章节键和动作定义。部分写入器使用出厂空结构的摘要，遇到自定义结构时会停止修改。

## 使用限制

- SDK 不包含关卡副本、工程档、角色模型或素材。需要同类物件时，先在副本中放置原型。entity.place 只从副本中选取，允许明确指定 prototype。
- 部分动作限定特定编辑器版本、初始表格、角色或组件。请依据 describe 和错误信息核对副本。跨关引用需要由作者在编辑器中确认。
- 离线检查覆盖字节结构、部分引用、节点端口、连线和读回。它无法判定编辑器是否接受所有字段、资源是否已安装、游戏运行效果和多人行为。标有 editorPending 的图还需要编辑器完成绑定。
- 错误会返回 ok 为 false 的 JSON 并以非零状态码退出。成功结果放在 result 内。接口不会连接游戏、安装文件或发布作品。
