# 用本关原型创建内容

以下动作只使用自己的超限关卡副本。先按 [SDK 步骤](README.md) 把副本放在 `workspace/`，查询原型、空闲编号和关卡摘要。用下面的命令运行请求，每次把一个 JSON 对象保存为 `workspace/request.json`。

```sh
python -I -S -B -X utf8 tools/qx.py --file workspace/request.json
```

```json
{"op":"inspect","base":"workspace/in.gil"}
```

先看结果中的 `entities`、`graphs` 和 `baseSha256`。用 `offset`、`limit` 翻页。查询某项动作的参数结构时，把下例的动作名换成表中任一项。

```json
{"op":"describe","key":"world.assets"}
```

准备好参数后使用 `op` 为 `call` 的请求，顶层填写 `key`、`base` 和 `params`。先省略输出路径预编并查看读回结果。要保留新副本，再在顶层填写原文件的 `baseSha256` 和未使用的 `out` 文件名。遇到原型不匹配、编号冲突、缺少页签等错误，先检查当前副本，勿猜测编号。

## 物件和人物

| key | params 中的必填项 | 适用条件与结果 |
| --- | --- | --- |
| world.assets | `ids`、`startId`、`offset` | 按数组顺序复制本关中独立、静态、未挂图的标准场景物件。保留旋转和缩放，位置加上 XYZ 偏移量，从 startId 连续编号，在各自的原页签中登记。没有跨文件导入或导出。 |
| world.whiteboxPlace | `prototype`、`id`、`name`、`position`、`rotation`、`size` | 原型必须是已有的标准动态白盒长方体，且未挂图。prototype 填实体编号，id 填新编号。沿用原型的模型和组件，用三个 XYZ 数组设置位置、旋转与缩放。size 每轴为 0.01 至 50。 |
| world.actor | `host`、`expectedTemplate`、`graphId`、`body`、`state`、`actionName`、`actionValue`、`confirmMapping`、`once` | 填入未挂图的标准动态宿主和对应模板编号。创建并挂载动作图。须先在编辑器内核实人物体型、状态槽、动作名和动作值，再将 confirmMapping 设为 true。工具能核对宿主结构、模板号和图挂载，无法从这些字段确认人物外观或动作表现。 |

单次播放要求 `once` 为真、动作值非零，并填写 `seconds`，单位为秒，范围为 0.03 至 86400。还要确保相邻的下一个图号可用，宿主支持定时器。定时器结束后在同一状态槽设置动作值 0。持续播放时将 `once` 设为假并省略 `seconds`。

## 操控技能与本地投射物

选择已登记在操控图页签下的本关原图。它的 `graphKind` 应为 20010，内部节点的图种应为 20002。可用 `inspect_graph` 加顶层 `base` 和 `graphId` 检查原图，若无法读出常量，回到编辑器核对投射物引用。两个动作都会创建新图并登记页签。可用 `name` 指定新图名称。

| key | params 中的必填项 | 适用条件与结果 |
| --- | --- | --- |
| combat.vehicleBoost | `graphId`、`speed`、`seconds`、`direction` | 从兼容的原图获取图头。若存在多种图头，另填 sourceGraphId 选择原图。非零方向向量会归一化，速度为米每秒，时长为秒。 |
| combat.localProjectile | `sourceGraphId`、`sourceProjectileId`、`graphId`、`projectileId`、`velocity`、`factionId` | 原图须是标准的五节点发射图，发射节点的投射物输入须引用指定原型。原型须是本地抛物线投射物。新图和新元件分别使用 graphId 与 projectileId，速度为非零 XYZ 初速度，阵营必须已登记。可另填 projectileName 指定未用名称。 |

两个动作默认保留原技能绑定。仅当确实需要切换已有瞬发操控技能时，同时提供 `bindSkillId` 和当前绑定的旧图号 `replaceGraphId`。此时还可填写 `cooldownMs` 修改冷却毫秒数。工具先核对技能配置和实例的对应关系，写入后分别读回。仍需在编辑器中确认触发、移动与碰撞表现。
