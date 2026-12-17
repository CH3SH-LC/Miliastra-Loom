# 在同一关卡内复用原型

下表的 11 个原型操作仅支持 7.2 超限模式。7.3 副本请先查看 `inspect` 结果，空列表表示当前接口没有可用原型。不要修改版本号来绕过检查。请在编辑器保存好原型，将你有权编辑的完整关卡副本放在项目的 `workspace/` 中。下表所有原型都来自当前输入副本。文末另列使用同一关卡两份副本的空技能恢复流程。

## 查找原型

把下面的请求保存为 `workspace/request.json`，在项目根目录运行 `python -I -S -B -X utf8 tools/qx.py --file workspace/request.json`。

```json
{"op":"inspect","base":"workspace/in.gil"}
```

先按用途查 `result.prototypes`。列表为空时，在自己的关卡中准备相应资产并重新保存。检测只列出受支持的结构，缺少候选时请勿猜测编号。

| 操作 | 原型来源 | 编辑器中需要的准备 |
| --- | --- | --- |
| `template.material` | `materials[].id` → `sourceId` | 创建一件原始默认材料，保留系统初始属性和默认道具页签 |
| `template.valuedItem` | 同上 | 另备本关原生货币和背包模板 |
| `equipment.loadout` | 同上 | 默认角色已有背包，尚无装备栏 |
| `equipment.drop` | `pickups[].preview` → `source` | 一个内容固定、仅含一种道具的掉落物，有元件、预览和唯一场景实例 |
| `skill.createBlank` | `blankSkills[].id` → `sourceId` | 在默认技能页签建普通技能，保留默认参数和空轨道 |
| `creature.place` | `creatures[].id` → `source` | 在元件编辑区保留一只原生水灵或火灵预览，使用同一条记录的 `template` |
| `creature.deploy` | `creatures[].id` → `source` | 使用已有预览或上一步写出的预览 |
| `creature.converse` | `result.sceneCreatures[].id` 或受支持的访客编号 → `entityId` | 已布设、明确属于阵营 1、尚无交互选项的水灵、火灵或访客 |
| `patrol.deploy`、`world.patrol` | `patrols[].id` → `source` | 选择 `action` 为 `patrol.deploy` 的原型，要求双点路径及已有巡逻和交战状态图 |
| `patrol.visit` | `patrols[].id` → `source` | 选择 `action` 为 `patrol.visit` 的原型，要求玩家阵营、已配置目标点变量及行走状态图 |

用 `{"op":"describe","key":"equipment.drop"}` 查询所选动作的必填和可选字段。调用方式见 [离线 SDK](README.md)。每个动作都先检查原型、编号和引用，再对结果重新解析。保存时请添加顶层 `baseSha256` 和新文件路径 `out`，随后对输出文件再执行 `inspect`。

## 参数与读回

新编号须为空闲的正整数。下面的计算式用于明确编号类型。取 1 到 4194303 之间的序号，按 `(256 + 类型) × 4194304 + 序号` 得到候选值。确认关内未登记也未被引用后再用。新路径用类型 0，物件用 1，造物用 2，普通技能用 6，道具用 8，装备类型用 12，装备栏用 19。每个操作中的不同新对象都要分配不同编号。

- 材料和定价道具需要新 `id`、`name`。定价另填 `currency` 及整数 `price`，范围 1–9999。读回 `templates` 和 `nativeInventory.valuedItems`。商店上架及交易逻辑另配。
- 装备栏需要新 `typeId`、`typeName`、`bagId`、`slot` 和 `items`。每项含新道具 `id`、`name`，共 1–4 件，同槽，每件堆叠上限为 1。用 `nativeEquipment` 核对类型、栏位和物品。掉落物需要三个新物件编号 `prefab`、`preview`、`id`，另填 `name`、`position`、本关 `itemId` 和不超过堆叠上限的正整数 `count`。拾取、穿戴与卸下分别试玩确认。
- 空技能需要新 `id` 和 `name`。在 `nativeSkills` 中核对 `matchingPair` 和 `matchesBlankTimeline`，然后另行配置动作及职业槽位。需要保留已有动作时，使用 `skill.clone`。
- 造物预览和部署都要提供新 `id`、`position`，可填 `yaw`，范围为 -360 到 360 度。预览还需 `name` 和同种 `template`。可选 `quiet=true` 仅将默认感知调至近零。阵营沿用来源，需要友方时可在部署前使用 `creature.faction`。部署后核对 `sceneCreatures`。交谈的 `labels` 含 1–4 个互异的中文选项，触发事件 307 需另接同一场景造物。
- 巡逻和访客都需要新造物元件 `prefab`、预览 `preview`、场景实例 `id`、独立路径 `pathId` 和新名称 `name`。路径与造物使用同一个名字。`patrol.deploy` 和 `patrol.visit` 还要填出生点 `position` 和恰好两个 `points`，每个路点都含 `position`、`rotation` 三维数组。`world.patrol` 改填 `fromPoint`、`toPoint` 两个不同坐标，首点为出生点，工具计算两个路点的水平朝向。
- 新巡逻造物沿用原型的决策图、状态图、感知和阵营，场景事件和交互需另配。访客共用 `sharedVariables` 列出的关卡变量，同一个目标变化可能影响多个访客。`fallback=turn` 时，闲置行为是朝指定方向转身。核对 `prototypes.patrols` 中的图号与 `managedPaths` 中的三份路径引用。

## 从同一关卡的旧副本恢复空技能

`skill.recoverDraft` 是独立的恢复操作。两份超限关卡必须具有相同的关卡编号和完全一致的编辑器版本字段，内容须有差异。只能恢复结构匹配的默认空技能及其原编号、名称、配对记录和页签。目标副本不得已使用或引用该编号。

1. 将两份独立的 `.gil` 副本放在 `workspace/` 内，分别执行 `inspect`。在旧副本的 `nativeSkills` 找到目标技能并检查其空轨道与配对状态。
2. 单独使用 `op=call` 和 `key=skill.recoverDraft`。顶层 `base` 填当前副本，`baseSha256` 填它的 `result.baseSha256`。在 `params` 中填写旧副本路径 `sourceFile`、旧副本的摘要 `sourceSha256` 和旧技能编号 `id`。不要将恢复操作放入 `batch`。
3. 先预编，再指定新的顶层 `out` 写出。对新文件执行 `inspect`，核对技能编号和配对。两份副本中任一发生变化时先重新获取摘要。

以下是写出请求的格式。把两个摘要替换为对应的 64 位十六进制字符串，把 `id` 的整个值替换为不带引号的整数。

```json
{
  "op": "call",
  "key": "skill.recoverDraft",
  "base": "workspace/current.gil",
  "baseSha256": "当前副本摘要",
  "out": "workspace/recovered.gil",
  "params": {
    "sourceFile": "workspace/earlier.gil",
    "sourceSha256": "旧副本摘要",
    "id": "旧技能编号"
  }
}
```

本工具检查的是离线副本。图连接的实际执行顺序、寻路、索敌、事件与角色操作仍需在编辑器中试玩核实。`runtimeVerified` 保持为 `false`。
