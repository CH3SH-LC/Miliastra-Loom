from __future__ import annotations
from contracts import load, pairs
import world_codec as w
from world_codec import need, step_node as node, expr_event as event, when
import world_nodes
import world_local


def _append(op, sub):
    offset = len(op['nodes'])
    for n in sub['nodes']:
        op['nodes'].append(n)
    for edge in sub['edges']:
        op['edges'].append({'kind': edge['kind'], **{k: [edge[k][0] + offset, edge[k][1]] for k in ('from', 'to')}})


def _tab(data, ident):
    s = w.system
    tabs = s._tabs(data)
    tab = s._get_tab(tabs, 4)
    need(tab.owner == 'root' and tab.type_code == 2 and all((m.group == 800 for m in tab.members)), '未找到实体图默认页签')
    need(all((m.member_id != ident for t in tabs for m in t.members)), '实体图编号存在页签冲突')
    records = w.graph.ng.read_level_table(data)[0].records
    ids = {r.graph_id for r in records if r.header.get(2) == 20000}
    need(ident in ids and all((m.member_id in ids for m in tab.members)), '实体图页签悬空引用')
    entries = s._field(s.g.parse_fields(s._payload(data)), 6).children()
    body = s._field(tab.raw, 3).children()
    entries[tab.index] = s._tab_body(tab, body + [w._m(5, w._v(1, 800), w._v(2, ident))])
    result, after = s._tab_write(data, tabs, entries)
    need(s._get_tab(after, 4).members == tab.members + [s.directory.Member(800, ident)], '实体图页签回读失败')
    return result


def workflow(data, key, a):
    ex = world_nodes.example
    warnings = []
    metadata = {'installed': False, 'networkCalled': False, 'mounted': False, 'editorTab': 4}
    if key == 'material':
        op = ex(863, a['graphId'])
        enabled = a['enabled']
        values = op['nodes'][2]['inputs']
        values.update({'1': enabled, '3': a['metallic']})
        if 'smoothness' in a:
            values['4'] = a['smoothness']
            op['edges'] = [e for e in op['edges'] if e['to'] != [3, 4]]
            del values['2']
            op['edges'].append({'kind': 'data', 'from': [2, 1], 'to': [3, 2]})
        warnings.append('仅供支持材质修改的普通物件。未提供平滑度时沿用原平滑度并采用默认生效类型；提供时沿用原生效类型。')
    else:
        metadata['packet'] = world_local.records(key, a)
        common = {'event': a['event'], 'graph_id': a['graphId']}
        if key == 'mirror':
            mode = a['query']
            d = {'随机': 4557, '主键区间': 4558, '好友凭证': 4559}[mode]
            if mode == '主键区间':
                need('low' in a and 'high' in a and (a['low'] <= a['high']), '主键区间缺失或倒置')
            else:
                need('low' not in a and 'high' not in a, '非区间请求不接受主键范围')
            if d == 4559:
                need('count' not in a, '指定凭证请求按列表读取，不能指定数量')
                op = ex(4548, **common)
                op['nodes'] = op['nodes'][:5]
                op['edges'] = [e for e in op['edges'] if max(e['from'][0], e['to'][0]) <= 5]
                _append(op, ex(4559, **common))
            else:
                need('count' in a, '随机请求须提供数量')
                op = ex(d, count=a['count'], low=a.get('low'), high=a.get('high'), **common)
            _append(op, ex(4560))
            op['deferOutput'] = True
            warnings.append('镜像模板需在目标关启用。4560 回调只读取请求事件名，字典输出等待编辑器绑定真正的镜像结构体。')
            warnings.append('本地数据包用于检查升级与截断，未写入 2_mirror_1，未设置服务器上传。')
        else:
            common['config'] = a['configId']
            if a['receive']:
                op = ex(4554, **common)
                _append(op, ex(4556))
                op['deferOutput'] = True
                warnings.append('4556 回调只读取请求事件名，通知内容列表等待编辑器选择目标模板的基础结构体。')
            else:
                need(len(a['fields']) == 3 and all((x['type'] == '浮点数' for x in a['fields'])) and (len(a['rows']) == 1), '发送图需一条记录和三个浮点成员。其他字段可生成接收图和本地校验包。')
                typ = {'id': (16448 << 16) + 1, 'name': a['name'], 'fields': [dict(name=x['name'], default=a['rows'][0][x['name']]) for x in a['fields']]}
                op = ex(4553, structure=typ, **common)
                warnings.append('发送示例的收件凭证来自触发者。发送、接收玩家关系必须在编辑器中复核。')
            warnings.append('通知配置编号、模板、1000 单位上限均须在编辑器核实。')
        op['name'] = a['name'] + ' · ' + op['name']
    data, report = w.graph.apply(data, op)
    data = _tab(data, op['graphId'])
    record = w.graph._record(data, op['graphId'])
    need([n.definition_id for n in record.nodes] == report['definitions'], '登记页签后节点不一致')
    metadata['compiled'] = report
    metadata['graph'] = op
    if report['needsEditorKernelBinding']:
        warnings.append('此图含没有静态内核镜像的结构体选择器，需由编辑器绑定并验证。')
    warnings.append('图已登记到默认实体图页签，未挂载到关卡实体，未执行。底档版本未升级。')
    return (data, metadata, warnings)
