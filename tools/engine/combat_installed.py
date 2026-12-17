from __future__ import annotations
from contracts import load, pairs
import graph_ops as graph
from graph_ops import _m, _v
import system_ops as sysops
DEFS = {'pushSwitch': 861, 'pushNative': 860, 'forceSwitch': 859, 'combatText': 3800, 'instanceSet': 857, 'instanceAdd': 858}
TITLES = {857: '设置指定技能实例冷却', 858: '增加指定技能实例冷却', 859: '设置造物扰动装置', 860: '激活/关闭原生推挤碰撞', 861: '激活/关闭额外推挤碰撞', 3800: '切换战斗文字提示过滤模板'}


def demand(test, message):
    if not test:
        raise ValueError(message)


def asset(definition):
    v = load('extensions')['combat'][str(definition)]
    return ([{int(k): item for k, item in h.items()} for h in v['headers']], v['types'])


def signatures(headers):
    return [_m(index, *(_v(k, v) for k, v in sorted(h.items()))) for index, h in enumerate(headers, 2)]


def create(blob, step, key=None):
    step = dict(step)
    demand(step.pop('typedNew', '7.3') == '7.3', '安装节点版本不符')
    demand(step.get('graphKind') == 20000 and len(step.get('nodes', ())) >= 2, '需要包含上游的服务器图')
    definition = step['nodes'][-1]['def']
    demand(definition in TITLES and (key is None or DEFS[key] == definition), '请将安装版执行节点放在最后')
    shape = 242 if definition in (860, 861) else 302
    original, standard = asset(shape)
    desired, pins = asset(definition)
    inputs = dict(step['nodes'][-1].get('inputs', {}))
    supplemental = {}
    expected = {int(k): v for k, v in inputs.items()}
    if definition in (857, 858):
        tail = 739 if definition == 857 else 740
        standard = standard + asset(tail)[1][4:]
        demand(set(inputs) in ({'1', '2', '3'}, {'2', '3'}), '请提供冷却秒数和最大冷却限制')
        demand(definition != 857 or graph._number(inputs['2']) >= 0, '设置冷却不能使用负数')
        for i in (2, 3):
            supplemental[i], expected[i] = graph._constant(tail, 20000, i, inputs.pop(str(i)))
    demand(standard == pins, '参考端口与安装资源不同')
    spec = {**step, 'nodes': [*step['nodes'][:-1], {**step['nodes'][-1], 'def': shape, 'inputs': inputs}]}
    scratch, report = graph.apply(blob, spec)
    ref = graph._record(scratch, step['graphId'])
    target = ref.nodes[-1]
    old = signatures(original)
    new = signatures(desired)
    demand([sysops._field(target.fields, n) for n in (2, 3)] == old, '参考执行节点签名错误')
    template = graph._insert_pins(_m(3, *target.fields), supplemental, 20000, {}) if supplemental else _m(3, *target.fields)
    replacement = _m(3, *(new[f.number - 2] if f.number in (2, 3) else f for f in template.children()))
    fields = [replacement if f == _m(3, *target.fields) else f for f in ref.raw]
    result = graph._compiler()._insert_graph_record(blob, _m(1, _m(1, *fields)))
    emitted = graph._record(result, step['graphId'])
    demand(list(emitted.raw) == fields and emitted.nodes[-1].definition_id == definition, '安装版节点回读失败')
    values = {v.port_index: v.value for v in graph.edges.parse_values(emitted.nodes[-1])}
    demand(values == expected, '安装版节点输入回读失败')
    demand(all((graph.edges.parse_connections(a) == graph.edges.parse_connections(b) for a, b in zip(ref.nodes, emitted.nodes))), '安装版连线回读失败')
    return (result, {**report, 'definitionId': definition, 'nodeTitle': TITLES[definition], 'constants': report['constants'] + len(supplemental), 'pinValues': values, 'runtimeVerified': False})
