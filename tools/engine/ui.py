from __future__ import annotations
import engine
import graph_ops as graphs
import logic_ops


def check(value, message):
    if not value:
        raise ValueError(message)


def node(definition, *values):
    return {'node': definition, 'args': {str(i): v for i, v in enumerate(values)}}


def graph_step(action, p):
    key = action.split('.')[-1]
    e = {'from': 'event', 'port': 0}
    i, active, config = (p.get('index'), p.get('enabled'), p.get('configId'))
    start = p.get('event', 71)
    if key in ('onButton', 'onSwitch'):
        check(i != p['target'], '来源和目标索引不能相同')
        start = 316
        step = {'if': {'node': '是否相等', 'args': {'输入1': {'from': 'event', 'port': 3}, '输入2': {'type': 'int', 'value': i}}}, 'then': [node(384, e, p['target'], 1901 if active else 1902)]}
    elif key == 'groupState':
        step = node(384, e, i, {'show': 1901, 'hide': 1902, 'close': 1900}[p['state']])
    elif key in ('richHelp', 'queueVisibility'):
        start = 316
        rich = key == 'richHelp'
        show = p['openButton' if rich else 'showButton']
        second = p['closeButton' if rich else 'hideButton']
        check(len({show, second, i}) == 3, '两枚按钮和显示目标需有不同索引')

        def matched(index):
            return node('是否相等', {'from': 'event', 'port': 3}, {'type': 'int', 'value': index})
        step = {'if': matched(show), 'then': [node(384, e, i, 1901)], 'else': [{'if': matched(second), 'then': [node(384, e, i, 1900 if rich else 1902)]}]}
    elif key == 'statusGrant':
        step = [node(384, e, i, 1901), node(297, e, e, p['statusId'], p['layers'], {'default': True})]
    elif key == 'statusDigits':
        step = {'if': node(508, e, p['statusId']), 'then': [node(384, e, i, 1901)], 'else': [node(384, e, i, 1902)]}
    elif key == 'popupText':
        step = [node(22, e, p['variable'], {'type': 'string', 'value': p['text']}, False, False), node(384, e, i, 1901)]
    elif key == 'followCamera':
        step = node(818, e, node(75, p['target']), p['camera'])
    elif key == 'resetCamera':
        step = node(819, e)
    elif key == 'libraryGroup':
        step = node(383 if active else 521, e, i)
    elif key in ('play', 'playFull'):
        step = node(827, e, i)
    elif key == 'closeCards':
        step = node(641, e, i)
    elif key == 'openCards':
        a, b = (p['values'], p['cards'])
        check(len(a) == len(b) == len(set(a)) == len(set(b)) and p['default'] in a, '选择结果与显示项须一一对应，默认值应在结果内')
        step = node(632, e, i, float(p['seconds']), {'list': a}, {'list': b}, 1, 1, 3510, 0, 0, {'list': [p['default']]})
    elif key == 'floatPage':
        check(len(set(p['items'])) == len(p['items']), '列表项重复')
        step = node(828, e, i, {'tabs': [{'index': p['listIndex'], 'items': p['items']}]}) if active else node(824, e, i)
    elif key == 'cursorBox':
        step = node(854, 45, e, i, active)
    elif key == 'preset':
        step = node(66, e, i, p['value'])
    elif key == 'music':
        step = node(597, e, i, 0.0, float(p['seconds']), p['volume'], p['loop'], 0.0, 1.0, True)
    elif key == 'light':
        step = node(667, e, i, active)
    elif key == 'bubble':
        step = node(631, e, config)
    elif key == 'timeline':
        step = node(94 if p['loop'] else 93, config, e, p['socket'], True, True, {'vector3': [0.0, 0.0, 0.0]}, {'vector3': [0.0, 0.0, 0.0]}, 1.0, True)
    else:
        raise ValueError('未登记图操作')
    return dict(op='logic.when', event=start, graphId=p['graphId'], entityId=p['entityId'], name='UI_' + key + '_' + str(p['graphId']), actions=step if isinstance(step, list) else [step], registerInGraphTab=0, allowSharedGraphTab=True)


def gil_file(data, p, src):
    level, entities, table = engine._read(src)
    check(graphs._mode(src) == 'beyond', '只允许超限')
    if data['mode'] == 'graph':
        check(p['graphId'] != level.level_id, '图编号与关卡重复')
        if data['action'] in ('ui.groupState', 'ui.libraryGroup', 'ui.play', 'ui.playFull', 'ui.closeCards', 'ui.openCards', 'ui.floatPage', 'ui.onButton', 'ui.onSwitch', 'ui.richHelp', 'ui.statusGrant', 'ui.statusDigits', 'ui.popupText', 'ui.queueVisibility', 'ui.queueWriteDraft', 'ui.combatText', 'ui.followCamera', 'ui.resetCamera', 'ui.music'):
            import career_ops
            players = {ident for preset in career_ops.inspect(src)['playerPresets'] for ident in preset['instances']}
            check(p['entityId'] in players, '需要玩家实体作为宿主')
        if data['action'] == 'ui.followCamera':
            check(1077936128 < p['target'] < 1086324736 and any((x.entity_id == p['target'] for x in entities)), '目标物件或造物不存在')
        if data['action'] in ('ui.plates', 'ui.combatText', 'ui.queueWriteDraft'):
            if data['action'] == 'ui.plates':
                import node_build_dictionary as typed
                check(len(set(p['ids'])) == len(p['ids']), '铭牌 ID 不能重复')
                step = typed.nameplate_graph(p['graphId'], 'UI_plates_' + str(p['graphId']), p['ids'])
                created, graph = graphs.apply(src, step)
            elif data['action'] == 'ui.queueWriteDraft':
                import node_build_struct as structs
                step = structs.notification_graph(p['graphId'], 'UI_queue_' + str(p['graphId']), p['index'], p['itemIndex'], p['values'])
                created, graph = graphs.apply(src, step)
            else:
                import combat_installed
                step = {'op': 'graph.create', 'graphId': p['graphId'], 'graphKind': 20000, 'name': 'UI_combatText_' + str(p['graphId']), 'nodes': [{'def': p.get('event', 71)}, {'def': 3800, 'inputs': {'1': p['templateId']}}], 'edges': [{'from': [1, 0], 'to': [2, 0]}, {'kind': 'data', 'from': [1, 0], 'to': [2, 0]}]}
                created, graph = combat_installed.create(src, step, 'combatText')
            mounted, mount = graphs.apply(created, dict(op='graph.mount', entityId=p['entityId'], graphId=p['graphId']))
            result, tab = logic_ops._register_graph(mounted, 0, mount, True)
            if data['action'] == 'ui.queueWriteDraft':
                check(structs.verify(result, step)[-1] == 833 and graph['kernelBinding'] == 'pending-editor', '缺少队列绑定边界')
            detail = dict(graph=graph, mount=mount, graphTab=tab)
        else:
            step = graph_step(data['action'], p)
            result, detail = logic_ops.apply(src, step)
    else:
        import ui_native
        result, detail = ui_native.apply(data['action'], p, src)
    new, objects, records = engine._read(result)
    fields = engine._field_changes(level, new)
    allowed = {5, 6, 10} if data['mode'] == 'graph' else {9}
    check(result != src and set(fields) <= allowed, f'改动越界 {fields}')
    engine._check_mount_budget(new)
    if data['mode'] == 'graph':
        check(set(records.graph_ids) - set(table.graph_ids) == {p['graphId']}, '图未读回')
        host = next((o for o in objects if o.entity_id == p['entityId']))
        check(engine._mounts(host).count(p['graphId']) == 1, '宿主未挂图')
    return (result, dict(readback=detail, referencesVerified=False))
