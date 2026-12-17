from __future__ import annotations
import math
import world_codec as w
import world_tables
import world_flow
from world_codec import need, step_node as node, expr_event as event, when


def expand(actions, bindings):
    used = set()

    def subst(v):
        if type(v) is dict and set(v) == {'param'}:
            name = v['param']
            need(isinstance(name, str) and name in bindings, '缺少实参')
            used.add(name)
            return bindings[name]
        if type(v) is dict:
            return {k: subst(x) for k, x in v.items()}
        if type(v) is list:
            return [subst(x) for x in v]
        return v
    out = subst(actions)
    need(used == set(bindings), '提供了未引用的参数')
    return out


def verify_placed(data, steps):
    es = {e.entity_id: e for e in w.eng._read(data)[1]}
    for s in steps:
        meta = w.eng._entity_info(es[s['id']])
        need(meta['templateId'] == s['template'], '模型引用不一致')
        for field in ('position', 'rotation', 'scale'):
            expected = s[field] if isinstance(s[field], list) else [s[field]] * 3
            need(all((math.isclose(x, y, rel_tol=1e-05, abs_tol=0.0001) for x, y in zip(meta[field], expected))), field + ' 回读错误')


def native(key, a, title, initial):
    need(w.graph._mode(initial) == 'beyond', '仅支持超限关卡')
    data = initial
    dependencies = []
    info = {}
    steps = []
    permitted = {5, 6, 10}
    if 'host' in a:
        host = w.system._one((e for e in w.eng._read(data)[1] if e.entity_id == a['host']), '宿主')
        info['host'] = {k: v for k, v in w.eng._entity_info(host).items() if k in ('entityId', 'templateId', 'name', 'graphIds')}
    if key == 'layout':
        theta = math.radians(a['yaw'])
        x0, y0, z0 = a['origin']
        c, s = (math.cos(theta), math.sin(theta))
        for i, (x, y, z) in enumerate(a['points']):
            steps.append(dict(op='entity.place', id=a['startId'] + i, template=a['template'], prototype=a['prototype'], position=[x0 + x * c + z * s, y0 + y, z0 + z * c - x * s], scale=a['scale'], rotation=[0, a['yaw'], 0], dynamic=False, registerInSourceTab=True))
    elif key == 'id':
        data = w.object_id(data, a['source'], a['target'])
        info.update(oldId=a['source'], newId=a['target'], references=2)
        permitted = {5, 6}
    elif key == 'timer':
        data = world_tables.timer(data, a['name'], a['seconds'])
        steps = [when(a, title, [node(311, event(), a['name'])])]
        info.update(seconds=a['seconds'], timerName=a['name'])
        permitted.add(12)
    elif key == 'struct':
        data = world_tables.structure(data, a['name'], a['fields'], a['values'])
        info.update(structId=(16448 << 16) + 1, fields=a['fields'], nodeDefinitions=[1610612740, 1610612741, 1610612742])
        permitted = {6, 10}
    elif key == 'graphVar':
        steps = [when(a, title, [node(323, a['name'], dict(type=a['kind'], value=a['value']), a['notify'])])]
        info['declaration'] = {'name': a['name'], 'type': a['kind']}
    elif key == 'compound':
        steps = [when(a, a['name'], expand(a['actions'], a['bindings']))]
        info['expandedOnly'] = True
        dependencies.append('调用者须核对展开动作需引用的资源和参数。')
    elif key in ('deploy', 'loadDeploy'):
        need(a['host'] not in a['members'], '触发图不能挂载在同组延迟创建的成员上')
        need(a['graphId'] != a['group'], '组编号与激活图编号不能相同')
        if key == 'loadDeploy':
            report = w.load_report(data, a)
            need(set(a['members']) <= set(report['candidates']), '成员中有近处物件、初始状态不符或额外引用')
            need(not w.world_ops._static_flag(host) and (not w.deployment_issue(data, a['host'])), '触发物须为已初始创建、无挂图且无额外编号引用的动态物件')
            info.update(analysis=report, deferredCount=len(a['members']), runtimeLoadMeasured=False)
        data = w.deploy(data, a['name'], a['members'], a['group'])
        info.update(groupId=a['group'], deferred=a['members'])
        if key == 'loadDeploy':
            steps = [dict(op='entity.triggerBox', entityId=a['host'], size=a['size'], center=a['center']), when(a, title, [node(178, a['group'], True)], 92)]
            dependencies.append('需确认激活触发器的相对范围和进入路线。不会随离开事件卸载，不代表已降低负载分。')
        elif a['onTeleport']:
            steps = [when(a, title, [node(178, a['group'], True)], 289)]
            dependencies.append('需在指定宿主上收到玩家传送完成事件。')
        else:
            dependencies.append('初始组已关闭，须另配激活节点。')
        permitted.add(33)
    elif key in ('water', 'whitebox', 'prefabGroup'):
        labels = node(589, event())
        x, y = ({'vector3': a['position']}, {'vector3': a['rotation']})
        if key == 'prefabGroup':
            action = node(757, a['index'], x, y, event(), event(), a['level'], labels, True)
            dependencies.append(f"未确认元件组索引 {a['index']} 在目标关卡已登记。")
        else:
            need(10000000 <= a['template'] < 11000000, '请填写有效的模板编号')
            info.update(templateId=a['template'])
            action = node(252, a['template'], x, y, event(), event(), False, 1, labels)
            dependencies.append('请核实目标关卡的动态元件与模板编号。')
        steps = [when(a, title, [action])]
    elif key in ('mirror', 'notice', 'material'):
        data, info, dependencies = world_flow.workflow(data, key, a)
        permitted = {6, 10}
    elif key == 'scan':
        steps = [when(a, title, [node(735, event(), a['priority']), node(736, event(), a['index'])])]
        dependencies.append(f"宿主 {host.entity_id} 的扫描组件及模板序号 {a['index']} 尚未核实。")
    elif key == 'keyAction':
        data = w.key_action(data, a['graphId'], a['name'], a['actionId'])
        permitted = {6, 10}
        dependencies.append('请在角色技能事件轨道引用此图。')
    elif key == 'chat':
        channels = w.system._field(world_tables.fields(data), 36).children()
        ids = [w.system._field(r.children(), 1, 0).value for r in channels if r.number == 1]
        info['channelIndices'] = ids
        need(a['index'] in ids, '没有对应聊天频道。已登记索引 ' + str(ids))
        steps = [when(a, title, [node(769, a['index'], a['voice'], a['chat'])])]
    elif key in ('quest', 'box', 'rank', 'subscription', 'settle'):
        player = node(259, event(3))
        if key == 'quest':
            actions = [node(830, player, a['index'], a['amount'])]
            dependencies.append(f"未确认任务 {a['index']} 已配置、启用且关联奖励礼盒。")
        elif key == 'rank':
            actions = [node(659, player, a['result'], a['delta'])]
            dependencies.append('需要已开放竞技段位、未同时开放排行榜。')
        elif key == 'box':
            actions = [node(856, player, a['index'])]
            dependencies.append(f"未确认礼盒 {a['index']} 已存在且当前可展示。")
        elif key == 'subscription':
            actions = [{'if': node(855, player), 'then': [node(66, event(), a['state'], a['yes'])], 'else': [node(66, event(), a['state'], a['no'])]}]
            dependencies.append('在线订阅状态与目标物件的预设状态表尚未核实。')
        else:
            actions = [node(650, player, a['score']), node(652, player, a['result']), node(77, a['success'])]
        steps = [dict(op='entity.options', entityId=a['host'], labels=[title]), when(a, title, actions, 307)]
    else:
        raise ValueError('未知操作')
    if steps:
        data = w.apply_steps(data, steps)
    if key == 'graphVar':
        data = world_tables.graph_variable(data, a['graphId'], a['name'], a['kind'])
    if key in ('layout', 'assets'):
        verify_placed(data, steps)
    if 'graphId' in a and (steps or key == 'keyAction'):
        record = w.graph._record(data, a['graphId'])
        info.update(graphId=record.graph_id, definitions=[n.definition_id for n in record.nodes])
    old, new = (w.eng._read(initial)[0], w.eng._read(data)[0])
    changed = w.eng._field_changes(old, new)
    need(changed and set(changed) <= permitted, '修改了预期外的字段')
    return (data, dict(detail=info, steps=steps, unresolvedDependencies=dependencies))
