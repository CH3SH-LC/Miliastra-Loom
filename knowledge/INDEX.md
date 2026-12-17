# 千星奇域开发知识库

本手册包含 114 篇使用指南与 [故障速查表](CONFLICTS.md)中的 40 个排错场景。可按下方问题阅读，或用本地脚本按自然语言、节点编号和操作名检索。

## 从一个需求开始

1. 第一次操作请读[从自己的关卡开始](entries/entry-points.md)，保留可重开的原始文件。
2. 例如要实现“走近物件就能买东西”，先查[靠近物件弹出选项](entries/proximity-menu.md)，再按商店入口和背包归属拆开验证。
3. 先了解[证据边界](entries/evidence-levels.md)。每篇的“操作与输入”给出所需对象和条件，“排错与验收”说明应观察什么。

节点以“定义编号:图种”定位。操作名用于在配套接口目录中查定义。文中步骤包含编辑器手动操作和设计建议，具体自动化能力请核对目标版本的支持范围。离线一致性检查无法证明联机运行效果。

## 离线检索与维护

使用 Python 3.10 或更高版本，在本目录执行以下命令。第一条按问题查找，第二条检查链接与目录一致性。

```sh
python -I -S -B -X utf8 index.py find "靠近物件弹出商店选项" --limit 3
python -I -S -B -X utf8 index.py check
```

修改 `entries/` 内的 Markdown 源文件时请保持现有分节、标题和单行摘要。文件名使用稳定的英文短语，单词间加短横线。提问用 ` / ` 分隔，关键词用空格分隔，“另见”链接用顿号分隔。没有适用节点或操作时省去对应行。只使用自拟示例。

更新后运行 `python -I -S -B -X utf8 index.py rebuild`，再运行 `check`。生成物为本目录页与 [机器索引](MACHINE-INDEX.json)。脚本只读本目录中的资料，重建仅覆盖两个索引文件。检查范围是文档结构和引用，节点参数还需对照配套目录。

## 关卡与文件

| 想解决的问题 | 指南 |
| --- | --- |
| 写出被拒绝怎么办？ | [权限与文件锁排查](entries/access-errors.md) |
| 空白文件能直接加地形吗？ | [辨认空关和完整底稿](entries/baseline-shape.md) |
| 我只有一个空白关卡，先做什么？ | [从自己的关卡开始](entries/entry-points.md) |
| 关卡打开卡住怎么办？ | [从报错定位失败阶段](entries/error-triage.md) |
| 预演通过后如何交付？ | [从工程副本交付成果](entries/handoff.md) |
| 改文件名就可以出现在关卡列表吗？ | [另存文件、改标题和独立关卡](entries/identity.md) |
| 两个关卡同名怎么选？ | [辨认目标关卡](entries/locate-level.md) |
| 如何同时改图和实体？ | [把改动放进新副本](entries/offline-build.md) |
| 工具说成功，重新打开没变？ | [验证保存内容](entries/readback.md) |
| 发现修改不对怎样撤回？ | [备份与回退](entries/rollback.md) |
| 没有改内容，文件摘要为什么变了？ | [重存差异与冲突](entries/save-diff.md) |
| 提交超时是不是失败了？ | [保存中断后辨别状态](entries/save-race.md) |
| 放脚本后为什么打不开了？ | [区分脚本工作区与关卡内容](entries/script-files.md) |
| 几个人能同时编辑同一份吗？ | [防止并发覆盖](entries/single-writer.md) |
| 编辑器里改过了，玩家为什么看不到？ | [分清编辑、保存和发布](entries/state-layers.md) |
| 重开后进度消失怎么办？ | [检查试玩进度来源](entries/trial-progress.md) |
| 升级以后能用旧关卡吗？ | [判断旧数据能否沿用](entries/version-boundaries.md) |

## 地形与布景

| 想解决的问题 | 指南 |
| --- | --- |
| 挂件能跟着主体走吗？ | [宿主装饰与独立物件](entries/attachments.md) |
| 门消失了为什么还挡路？ | [分别控制显隐、阻挡和攀爬](entries/collision-climb.md) |
| 物件为什么飘在地面上？ | [把格子换算成世界位置](entries/coordinate-frames.md) |
| 新建的是物件还是造物？ | [区分元件库的四类内容](entries/library-panels.md) |
| 怎样保留原型再铺一排相同物件？ | [从已有物件派生和布设](entries/linked-objects.md) |
| 两物件会相撞吗？ | [计算物体间的净距](entries/measure-clearance.md) |
| 旗子歪了怎样转正又不挪底座？ | [核对位移与旋转](entries/object-transforms.md) |
| 交互物放多大合适？ | [让物件看得见、够得着](entries/physical-prompts.md) |
| 看得到物件，走近却按不了？ | [放置可以操作的实体](entries/place-interactive.md) |
| 怎么照自己的草图搭地图？ | [把平面草图换到三维场景](entries/plan-layout.md) |
| 缩地图后出生点掉下去了？ | [缩小场地与删除地块](entries/reduce-terrain.md) |
| 怎样整理自己的地图和模型尺寸？ | [维护自有场景参照](entries/reference-assets.md) |
| 路边摆件进入游戏就不见了？ | [编辑器可见，试玩时消失](entries/scenery-visibility.md) |
| 搜索到相似模型，怎么知道放得下？ | [按尺寸选择物件](entries/select-model.md) |
| 稻田边怎么挖一条有水的小沟？ | [改高度、材质与水面](entries/shape-ground.md) |
| 缺少地形表能当平地吗？ | [读取地形格与高度](entries/terrain-grid.md) |
| 边缘摆件没了是超界吗？ | [检查场景生效范围](entries/world-bounds.md) |

## 节点与接口

| 想解决的问题 | 指南 |
| --- | --- |
| 节点连好了怎么挂到物件？ | [从事件创建逻辑图](entries/author-graph.md) |
| 能读到组件就能新建吗？ | [确认组件是否可用](entries/component-contract.md) |
| 同名节点为什么有多个记录？ | [节点定义、变体与使用条件](entries/coverage-units.md) |
| 为什么输入有值却连不上？ | [泛型、默认值与常量](entries/generic-ports.md) |
| 节点设置错误，关联节点指哪个？ | [追查设置错误、信号和价格字典](entries/graph-errors.md) |
| 图有名字却没有内容？ | [回存后比对节点和边](entries/graph-roundtrip.md) |
| 为什么同一个数字在另一个口用不了？ | [分辨实体、模板与配置](entries/id-types.md) |
| 找到两个同名节点用哪个？ | [选择正确的图种与端口](entries/node-lookup.md) |
| 能写出就一定能用吗？ | [评估未经运行验证的节点](entries/node-reliability.md) |
| 同一功能有多个操作怎么选？ | [从手册选具体操作](entries/operation-guide.md) |
| 怎样把创建和挂载串起来？ | [组合请求与参数校验](entries/request-contract.md) |

## 移动与环境

| 想解决的问题 | 指南 |
| --- | --- |
| 镜头如何跟着移动物体？ | [跟拍、目标切换与退出](entries/camera-follow.md) |
| 镜头转反了怎么办？ | [调整并恢复玩家视角](entries/camera-heading.md) |
| 如何让物件沿脚印追过来？ | [延迟跟随与真实到达](entries/delayed-trail.md) |
| 船动起来后物件落在后面怎么办？ | [固定挂件与追踪速度](entries/fixed-follow.md) |
| 拿到物品说明跳板生效了吗？ | [跳跃、弹射与收集判定](entries/launch-vs-pickup.md) |
| 时间已经走到晚上，天怎么还是亮的？ | [时钟与画面光照](entries/lighting.md) |
| 站上木筏后怎么沿河道拐弯？ | [载具启动与抵达判定](entries/moving-platform.md) |
| 小车要沿原路返回怎么做？ | [沿路线移动与往返](entries/smooth-motion.md) |
| 开局设成下午两点半怎么写？ | [开场时刻、时间速度与天色](entries/start-clock.md) |
| 传送以后怎么确认落点？ | [区分瞬移、平滑移动和跨关](entries/teleport.md) |

## 交互与界面

| 想解决的问题 | 指南 |
| --- | --- |
| 按交互键有效，屏幕按钮却点不了？ | [可见按钮与点击热区](entries/button-hit.md) |
| 自定义进度条怎么接到玩法？ | [客户端脚本与交互控件](entries/client-widget.md) |
| 为什么一个人领了另一个人不能领？ | [谁能操作、谁获得结果](entries/interaction-scope.md) |
| 和小贩说话能选择购买或者告辞吗？ | [靠近物件弹出选项](entries/proximity-menu.md) |
| 提示出现了但不知道下一步去哪？ | [让交互反馈容易看懂](entries/readable-ui.md) |

## 背包与交易

| 想解决的问题 | 指南 |
| --- | --- |
| 背包还有格子为什么放不下？ | [容量、价值与扩容](entries/bag-capacity.md) |
| 按一下扣钱给货算商店吗？ | [固定兑换与自选商店](entries/barter.md) |
| 做错商品了能退料吗？ | [多材料订单与错单回收](entries/cancel-order.md) |
| 三块矿换一把剑如何防止扣错？ | [材料合成与安装](entries/craft-and-install.md) |
| 装备已经穿上，标志怎么还不亮？ | [穿戴事件没有驱动场景变化](entries/equipment-events.md) |
| 领取物品后背包没有变化？ | [核对交付与背包归属](entries/inventory-owner.md) |
| 物品捡到了却不能穿？ | [掉落物、拾取与装备分层](entries/loot-equipment.md) |
| 退出重进后能保留收集进度吗？ | [区分单局变量与跨局进度](entries/persistent-state.md) |
| 烹饪一份菜要扣哪些原料？ | [配方消耗与失败退料](entries/recipe-cost.md) |
| 有掌柜却打不开店？ | [把商店挂到场景实体](entries/shop-host.md) |
| 玩家买东西也能卖东西给店主吗？ | [同时配置出售与收购](entries/shop-tables.md) |
| 每个人开局发钱在哪里配？ | [开局余额与交易对账](entries/starting-money.md) |

## 职业与技能

| 想解决的问题 | 指南 |
| --- | --- |
| 角色出生和复活在哪里改？ | [战斗预设的职责](entries/battle-presets.md) |
| 翻滚用完三秒后才能再放怎么做？ | [冷却、连按与多段动作](entries/cooldown.md) |
| 职业数值配了，为什么进战没变化？ | [角色成长与战斗奖励](entries/encounter-flow.md) |
| 按攻击键没反应，点按钮却可以？ | [分开验证按键、资源与伤害](entries/input-feedback.md) |
| 普攻只闪一下怎样排查？ | [普攻闪断与动作打断](entries/interruptions.md) |
| 挥剑有动作却没伤害？ | [确认动作槽与命中时点](entries/native-action.md) |
| 换职业后怎样保留进度？ | [按职业推进任务与成长](entries/role-progression.md) |
| 如何给职业换招？ | [核对授技和真实按键](entries/skill-bar.md) |
| 做了普通技能，为什么左键不能用？ | [配置自定义技能与动作](entries/skill-definition.md) |
| 地面槽有绑定却没图标？ | [重存后技能图标缺失](entries/skill-roundtrip.md) |
| 最大体力报错时取哪个数字？ | [体力数值超限排查](entries/stamina-limits.md) |

## 造物与战斗

| 想解决的问题 | 指南 |
| --- | --- |
| 敌人已经锁定我，怎么没有攻击？ | [检查追击、出手与命中](entries/attack-feedback.md) |
| 两边敌对为什么不攻击？ | [造物已生成却站着不动](entries/battle-observation.md) |
| 元件库里有敌人，进场为什么看不见？ | [元件预览与场景部署](entries/deploy-creature.md) |
| 走到敌人脸上也不追我？ | [敌人看不见近处玩家](entries/detection-range.md) |
| 两支队伍为什么互不攻击？ | [检查双方的敌友关系](entries/factions.md) |
| 火球穿过木箱没造成伤害？ | [投射物穿过物件](entries/hit-layers.md) |
| 怎么让守卫沿路走，看见人再追？ | [从巡逻切换到战斗再返回](entries/patrol.md) |
| 技能子弹怎么发射？ | [投射物从发射到回收](entries/projectile-lifetime.md) |
| 加了状态为什么查不到？ | [施加状态后没有回调](entries/status-target.md) |
| 小怪全灭后怎样只生成一次首领？ | [召唤与补充敌人](entries/summon-reinforcements.md) |
| 吃东西后只让食用者加速十秒怎么做？ | [道具触发临时效果](entries/timed-status.md) |
| 靠近治疗装置为什么不回血？ | [触发区、能力和生命变化](entries/trigger-effect.md) |

## 玩法与结算

| 想解决的问题 | 指南 |
| --- | --- |
| 钓鱼怎么分阶段？ | [设计可中断的等待玩法](entries/activity-stages.md) |
| 怎么安排采集、制造、交付和再开局？ | [把多个系统串成一局](entries/chain-objectives.md) |
| 怎样从一句想法拆成具体操作？ | [把玩法做成闭合流程](entries/game-loop.md) |
| 每次进球只给红队一分怎么做？ | [物件过线与队伍计分](entries/goal-score.md) |
| 走到障碍前才停的关卡怎样找最短路？ | [检验滑行谜题的可解性](entries/sliding-puzzle.md) |
| 红队蓝队互打，怎样确定谁赢？ | [阵营对战与终局](entries/team-combat.md) |
| 一个按钮改变多处，怎样悔棋？ | [联动谜题与撤销](entries/undo-state.md) |

## 检索与验证

| 想解决的问题 | 指南 |
| --- | --- |
| 找到模型就能部署吗？ | [从素材名定位实际能力](entries/asset-discovery.md) |
| 某项参数填不了，编辑器也不支持吗？ | [查清功能与工具限制](entries/capability-scope.md) |
| 如何知道检查真能发现问题？ | [用反例验证排错结论](entries/counterexamples.md) |
| 很多东西一开局就加载，怎样分批出现？ | [按区域控制运行规模](entries/deployment-budget.md) |
| 离线回放算实测吗？ | [界定可以声称的验证结果](entries/evidence-levels.md) |
| 哪些问题靠文件就能定位？ | [失败后选择有效复查](entries/failure-review.md) |
| 为什么上传成功却进不了场？ | [从编辑限制查到运行负载](entries/load-budget.md) |
| 该从元件库还是节点图开始？ | [先找到编辑器里的负责模块](entries/native-entry.md) |
| 哪些操作值得实测？ | [挑选有区分力的试玩步骤](entries/playtest-plan.md) |
| 搜索不到怎么办？ | [用玩家表述查找功能](entries/search-method.md) |
| 知道想做什么，如何找到合适脚本？ | [从功能名找到可执行入口](entries/tool-discovery.md) |
| 更新后要重新做全部验证吗？ | [版本更换后的最小回归](entries/upgrade-check.md) |
