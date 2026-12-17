# 离线查询与检查

要知道牵引时间够不够、存档会不会截断，或查询自己整理的造物资料，可以用这个入口。它只读输入，结果以 JSON 输出到终端。工具不会连接游戏、提交请求、分配真实资源或改写关卡。

## 运行第一个检查

在解压后的根目录建立 `workspace/`。把下面的 JSON 存成 UTF-8 文件 `workspace/request.json`。本例从原点向目标匀速移动 3 秒，进入半径 1 米的范围后停止。

```json
{
  "key": "combat.creatureForce",
  "params": {
    "source": [0, 0, 0],
    "anchor": [6, 0, 8],
    "offset": [0, 0, 0],
    "speed": 3,
    "holdSeconds": 3,
    "radius": 1
  }
}
```

```sh
python -I -S -B -X utf8 tools/reference.py --file workspace/request.json
```

检查 `result.reachesRadius` 和 `result.endpoint`。本例到目标的初始距离为 10 米，实际移动 9 米，停在 `[5.4, 0, 7.2]`。计算假定路径畅通、速度恒定，忽略碰撞和加减速。若起点已经在半径内，移动距离是零。

后面的示例使用同一命令，每次只放一个请求。也可通过标准输入或 `--json` 传入请求。工具接受动作名和完整章节动作标识。用以下命令查看各动作的参数类型和范围。

```sh
python -I -S -B -X utf8 qx.py describe combat.creatureForce
```

退出码 0 表示查询或计算已执行，仍须核对结果中的匹配数、兼容模式、截断或可达性。`runtimeVerified` 始终为 `false`。退出码 1 表示请求、资料或关卡不满足条件，请查看 `error`。请求和资料各限 4 MiB。请保管好输入及终端回执，它们可能含有自己的设计内容。

## 用自己的资料查找

在 `workspace/library.json` 中整理有权使用的资料。只需准备当前动作依赖的部分。下面的名称与素材编号为虚构示例，仅用于演示本地筛选。

```json
{
  "actions": {"铜鸢": {"游走": ["振翅", "展翼"], "驻守": ["展翼"]}},
  "skills": {"铜鸢": [{"name": "横扫", "tags": ["回旋"]}]},
  "effects": {"移动": ["滑行", "腾跃"]},
  "prefabs": [{"name": "拱门", "templateId": 16, "category": "构件"}]
}
```

将下面的请求存入 `workspace/request.json`。结果中的 `compatibleModes` 应为 `["游走"]`。未登记的造物会报错，已登记但不兼容的行为会得到空数组。

```json
{"key":"combat.idleBehavior","catalog":"workspace/library.json","params":{"creature":"铜鸢","idle":"振翅"}}
```

其他查询保持 `catalog` 不变，按表替换 `key` 和 `params`。所有查询都返回所用资料的 `sourceSha256`，便于核对版本。

| key | params | 结果与限制 |
| --- | --- | --- |
| combat.idleBehavior | `{"creature":"铜鸢","behaviorMode":"游走","idle":"展翼"}` | 在 actions 中按造物全名查询。模式与行为均可省略。 |
| combat.creatureSkills | `{"creature":"铜鸢","nameContains":"扫","tag":"回旋"}` | 在 skills 中按技能名片段和完整标签筛选，返回名称和标签。 |
| combat.statusPool | `{"contains":"滑","baseValue":20,"delta":5,"adjustment":0.2,"factor":2,"correction":-1}` | 在 effects 中按名称筛选。给出基础值时另算数值，本例结果为 59。比例用小数，公式不检查效果是否实际生效。 |
| world.center | `{"query":"门","category":"构件","count":5}` | 在 prefabs 中按名称或编号片段搜索，类别可省略。total 为匹配总数，items 最多返回 count 条。 |

## 只需要参数的检查

### 存档数据兼容性

```json
{
  "key": "world.save",
  "params": {
    "name": "收藏",
    "fields": [{"name": "印记", "type": "整数列表", "maxLength": 2}],
    "rows": [{"印记": [3, 4, 5]}],
    "limit": 1
  }
}
```

`limit` 控制记录条数，`maxLength` 控制每个列表的长度。列表必须指定长度，标量须省略该字段。每条记录须与声明的字段名和类型一致。本例的 `packet.rows` 只保留前两枚印记，`lossless` 为假，`losses` 会列出损失。升级检查可传旧字段数组 `previous` 和旧记录容量 `previousLimit`。旧字段须保留名称、类型与顺序，容量只能维持或增加。实际数据量限制和模板启用状态仍需在编辑器内确认。

### 发布条件、试玩名单和协作分段

只用角色代称填写名单，不需要提供账号。将表中动作和参数放在请求的 `key` 和 `params` 字段内。

| key | params | 如何判断 |
| --- | --- | --- |
| world.early | `{"history":["先行体验"],"next":"正式"}` | 按时间顺序检查。进入正式版本后再请求先行体验会报错。 |
| world.multiplayer | `{"hostName":"甲","ready":["甲","乙"],"left":[],"invitedToday":2,"pendingSeconds":[7,15],"seats":3}` | 按每日 16 次邀请、等待满 15 秒过期计算，expiredIndices 从 0 开始。离场者须在原名单中，离场后不满足房主重试条件。线上规则可能变更，请复核。 |
| world.collab | `{"assignments":[{"owner":"道具","part":1,"typeId":2,"start":7,"count":2}],"reserved":[]}` | 传入已用的全部编号，检查区间冲突。每段起止编号都在返回范围内，不会自动同步或锁定。 |

## 检查自己的关卡副本

只把有权处理的独立超限关卡副本放进 `workspace/`，文件须小于 64 MiB。把相对路径放在顶层 `base`，不要指定 `out`。可选的 `baseSha256` 用于锁定输入版本。详见 [SDK 的副本检查](README.md)。

```json
{"key":"world.load","base":"workspace/in.gil","params":{"viewer":[0,0,0],"cellSize":4,"radiusCells":2}}
```

| key | params | 检查内容 |
| --- | --- | --- |
| world.load | 见上例 | 按 X、Z 位置把物件划入方格，统计密度。候选列表只筛选格网范围外的动态物件。仍须核对挂图、碰撞、路线和动态引用。格网数量无法预测帧率。 |
| combat.saveInspect | `{}` | 读取局内存档结构、字段默认值和动态节点编号。空数组表示没有发现可识别的结构，无法据此判断玩家进度。 |
| combat.pushRegion | 见下方字段 | 核对造物与挂点，计算长方体的中心、八个角和轴对齐包围盒。 |

对 `combat.pushRegion`，先用 SDK 的 `inspect` 找到同时具有技能与 AI 配置的造物。把该实例的编号填入 `entityId`，从它的 `attachmentIds` 选取挂点名填入 `socket`。其余字段也都放在 `params` 中。

- `socketPosition` 为实际挂点的世界坐标，`offset` 为局部中心偏移，`size` 为沿三轴的完整尺寸，均按 XYZ 排列，单位为米。
- `yawDegrees` 为挂点与碰撞区合成的世界偏航角。Y 轴向上，正 90 度将局部 Z 正方向转向世界 X 正方向。位置和角度由调用者提供，工具不会从动作动画中测量挂点。
