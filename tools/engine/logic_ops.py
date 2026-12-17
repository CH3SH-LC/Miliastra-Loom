from __future__ import annotations
from contracts import load, pairs
from collections import Counter
import graph_ops
import entity_geometry
import system_ops
OPS = {'logic.when': {'description': '把事件和按顺序执行的动作生成 20000 实体图，并挂到 entityId。event 和 node 可填唯一中文名或整数定义 ID。args '
                               "键用输入名或从 0 起的序号。值可填该端口支持的常量，或 {from:'event',port:'事件源实体'}，或 "
                               '{from:1,port:0} 引用第一个动作的第 0 个输出。有固定 requiredValue 的运算符 op '
                               '可省略，其余输入都要填写。查询和运算可嵌套在参数里，用 {node, args, port} 选取输出。仅有一个输出时可省略 '
                               'port。泛型输出在 outputs 按端口指定类型。变量变化事件用 {node, outputs} '
                               '同时声明变化前值和变化后值的相同类型。枚举可填精确选项名或数字。动作数组末尾可用 {if, then, else} 双分支，可嵌套，else '
                               '可省略。动作序号沿所在分支从 1 起累计，不含查询、运算和分支本身。在超限关卡可填 registerInGraphTab '
                               '为同一宿主已挂载的实体图编号，将新图登记到该图所在的页签。填 0 使用超限模板根页签 4，须为空或仅含同宿主实体图。配合 0 显式开启 '
                               'allowSharedGraphTab 后，允许多个实体共用此页签，但页签中的每张图必须在本关唯一挂载。省略页签参数时保持原目录。',
                'required': ['name', 'entityId', 'graphId', 'event', 'actions'],
                'optional': ['registerInGraphTab',
                             'allowSharedGraphTab',
                             'shareEntityQueries',
                             'shareActionInputs',
                             'shareBranchInputs']}}


def _resolve(ref, mode, *families):
    label = '、'.join(families)
    if isinstance(ref, str) and ref:
        matches = [row['definitionId'] for row in graph_ops._specs().values() if row['graphKind'] == 20000 and row['mode'] in ('both', mode) and (row['family'] in families) and (row['name'] == ref)]
        if len(matches) != 1:
            raise ValueError(f'{label} {ref!r} 在当前模式中匹配 {len(matches)} 项，请用 search 查询定义 ID')
        ref = matches[0]
    row = graph_ops._definition(ref, 20000, mode)
    if row['family'] not in families:
        raise ValueError(f"{row['name']} 不是{label}")
    if row['definitionId'] in (300000, 300001):
        raise ValueError('信号需要独立的名称和参数契约，不能作为普通事件或动作使用')
    shape = (row['execIn']['count'], row['execOut']['count'])
    expected = {'事件节点': (0, 1), '执行节点': (1, 1), '流程控制节点': (1, 2)}
    if shape != expected.get(row['family'], (0, 0)):
        raise ValueError(f"{row['name']} 含多路控制流，请用 graph.create")
    return row


def _pin(ports, key, label):
    if isinstance(key, str) and key.isascii() and key.isdecimal():
        key = graph_ops._index(key)
    if type(key) is int:
        found = [port for port in ports if port['index'] == key]
    else:
        found = [port for port in ports if key and port.get('name') == key]
    if len(found) != 1:
        options = [(p['index'], p.get('name')) for p in ports]
        raise ValueError(f'{label} 端口 {key!r} 匹配 {len(found)} 项。请选择 {options}')
    return found[0]['index']


def _named_ports(values, ports, label):
    if not isinstance(values, dict):
        raise ValueError(f'{label} 端口参数必须是对象')
    result = {}
    for key, value in values.items():
        index = _pin(ports, key, label)
        if index in result:
            raise ValueError(f'{label} 端口 {index} 重复赋值')
        result[index] = value
    return result
_READ_ONLY = frozenset((50, 319, 128, 99, 10, 516, 12, 9, 225, 11, 200, 244, 14, 75, 226, 232, 230, 227, 248))


def _deterministic(value):
    if not isinstance(value, dict):
        return True
    if 'from' in value:
        return value['from'] == 'event'
    if 'node' not in value:
        return True
    args = value.get('args', {})
    return value['node'] in _READ_ONLY and isinstance(args, dict) and all((_deterministic(arg) for arg in args.values()))


class _Flow:

    def __init__(self, event, mode, share_entity_queries=False, share_action_inputs=False, share_branch_inputs=False):
        self.mode = mode
        self.nodes = [{'def': event['definitionId']}]
        self.edges = []
        self.entity_queries = {} if share_entity_queries else None
        self.action_inputs = {} if share_action_inputs or share_branch_inputs else None
        self.share_branch_inputs = share_branch_inputs

    def _value(self, value, previous):
        if isinstance(value, dict) and 'from' in value:
            graph_ops._keys(value, ('from', 'port'))
            index = 0 if value['from'] == 'event' else graph_ops._integer(value['from'], 'from', 1, len(previous) - 1)
            source, row = previous[index]
        elif isinstance(value, dict) and 'node' in value:
            graph_ops._keys(value, ('node',), ('args', 'port', 'outputs'))
            row = _resolve(value['node'], self.mode, '查询节点', '运算节点')
            if self.action_inputs is not None and _deterministic(value):
                key = repr(value)
                if key not in self.action_inputs:
                    self.action_inputs[key] = self._emit(row, value, previous)
                source = self.action_inputs[key]
            else:
                source = self._emit(row, value, previous)
            if 'port' not in value and len(row['valueOutputs']) == 1:
                return [source, row['valueOutputs'][0]['index']]
        else:
            return None
        return [source, _pin(row['valueOutputs'], value.get('port'), row['name'])]

    def _emit(self, row, item, previous):
        inputs = _named_ports(item.get('args', {}), row['valueInputs'], row['name'])
        missing = []
        for pin in row['valueInputs']:
            index = pin['index']
            if index in inputs:
                continue
            if pin['name'] == 'op':
                fixed = graph_ops.input_hint(row['definitionId'], 20000, index).get('requiredValue')
                if fixed is not None:
                    inputs[index] = fixed
                    continue
            missing.append(pin['name'] or index)
        if missing:
            raise ValueError(f"{row['name']} 缺少输入 {missing}")
        queries = self.entity_queries
        if queries is not None and row['definitionId'] == 75 and ('outputs' not in item) and (len(inputs) == 1) and (type(inputs.get(0)) is int):
            guid = inputs[0]
            if guid in queries:
                return queries[guid]
            queries[guid] = len(self.nodes) + 1
        node = {'def': row['definitionId'], 'inputs': {}}
        if 'outputs' in item:
            ports = _named_ports(item['outputs'], row['valueOutputs'], row['name'])
            node['outputs'] = {str(k): v for k, v in ports.items()}
        self.nodes.append(node)
        number = len(self.nodes)
        for dest, value in sorted(inputs.items()):
            source = self._value(value, previous)
            if source:
                self.edges.append({'kind': 'data', 'from': source, 'to': [number, dest]})
                continue
            if isinstance(value, str):
                hint = graph_ops.input_hint(row['definitionId'], 20000, dest)
                if hint['literal'] == 'enum':
                    choices = [o['value'] for o in hint['options'] if o['name'] == value]
                    if len(choices) != 1:
                        raise ValueError(f"{row['name']} 枚举项 {value!r} 不明确，可选 {hint['options']}")
                    value = choices[0]
            node['inputs'][str(dest)] = value
        return number

    def actions(self, items, start, previous):
        if not isinstance(items, list) or not items:
            raise ValueError('actions、then、else 必须是非空动作数组')
        for i, action in enumerate(items):
            branch = isinstance(action, dict) and 'if' in action
            if branch:
                graph_ops._keys(action, ('if', 'then'), ('else',))
                if i != len(items) - 1:
                    raise ValueError('if 必须放在当前动作数组末尾，后续动作需移入对应分支')
                row = _resolve(2, self.mode, '流程控制节点')
                item = {'args': {'0': action['if']}}
            else:
                graph_ops._keys(action, ('node',), ('args', 'outputs'))
                row = _resolve(action['node'], self.mode, '执行节点')
                item = action
            if self.action_inputs is not None and (not self.share_branch_inputs):
                self.action_inputs.clear()
            number = self._emit(row, item, previous)
            self.edges.append({'from': start, 'to': [number, row['execIn']['ports'][0]['index']]})
            if branch:
                if self.share_branch_inputs and 'else' in action:
                    inherited = self.action_inputs.copy()
                self.actions(action['then'], [number, 0], previous.copy())
                if 'else' in action:
                    if self.share_branch_inputs:
                        self.action_inputs = inherited
                    self.actions(action['else'], [number, 1], previous.copy())
                return
            if self.share_branch_inputs:
                self.action_inputs.clear()
            start = [number, row['execOut']['ports'][0]['index']]
            previous.append((number, row))


def _expand(op, mode):
    graph_ops._keys(op, ('op', 'name', 'graphId', 'entityId', 'event', 'actions'), ('registerInGraphTab', 'allowSharedGraphTab', 'shareEntityQueries', 'shareActionInputs', 'shareBranchInputs'))
    share = op.get('shareEntityQueries', False)
    if type(share) is not bool:
        raise ValueError('shareEntityQueries 须为布尔值')
    local = op.get('shareActionInputs', False)
    if type(local) is not bool:
        raise ValueError('shareActionInputs 须为布尔值')
    if 'allowSharedGraphTab' in op and (type(op['allowSharedGraphTab']) is not bool or op.get('registerInGraphTab') != 0):
        raise ValueError('allowSharedGraphTab 须为布尔值，且只适用于 registerInGraphTab=0')
    entry = op['event']
    if not isinstance(entry, dict):
        entry = {'node': entry}
    graph_ops._keys(entry, ('node',), ('outputs',))
    event = _resolve(entry['node'], mode, '事件节点')
    outputs = _named_ports(entry.get('outputs', {}), event['valueOutputs'], event['name'])
    if event['definitionId'] in (36, 351) and (outputs.keys() != {3, 4} or outputs[3] != outputs[4]):
        raise ValueError('变量变化事件需在 event.outputs 中为变化前值、变化后值声明相同的标量类型')
    branches = op.get('shareBranchInputs', False)
    if type(branches) is not bool:
        raise ValueError('shareBranchInputs 须为布尔值')
    flow = _Flow(event, mode, share, local, branches)
    if outputs:
        flow.nodes[0]['outputs'] = {str(k): v for k, v in sorted(outputs.items())}
    flow.actions(op['actions'], [1, event['execOut']['ports'][0]['index']], [(1, event)])
    return {'op': 'graph.create', 'name': op['name'], 'graphId': op['graphId'], 'graphKind': 20000, 'nodes': flow.nodes, 'edges': flow.edges}


def _check_shared_tab(data, tabs, tab, records, target):
    references = Counter((m.member_id for t in tabs for m in t.members))
    graphs = Counter((r.graph_id for r in records))
    mounts = Counter()
    entities = set()
    for record in entity_geometry.read_entity_records_blob(data):
        wrappers = graph_ops.gm._kind3_wrappers(record.fields)
        if record.entity_id in entities or len(wrappers) > 1:
            raise ValueError('图宿主或挂载组件不唯一')
        entities.add(record.entity_id)
        if wrappers:
            mounts.update(graph_ops.gm._mounted(wrappers[0][1]))
    for gid in [target, *(m.member_id for m in tab.members)]:
        if graphs[gid] != 1 or mounts[gid] != 1 or references[gid] != int(gid != target):
            raise ValueError(f'共享页签中图 {gid} 需要唯一的图记录、页签和宿主')


def _register_graph(data, source_id, mount, shared=False):
    source = graph_ops._integer(source_id, 'registerInGraphTab', 0)
    target = mount['graphId']
    if source and (source == target or mount['mounted'].count(source) != 1):
        raise ValueError('registerInGraphTab 必须指定同一宿主已挂载的旧图')
    tabs = system_ops._tabs(data)
    if source:
        owners = [tab for tab in tabs for member in tab.members if member.member_id == source]
        if len(owners) != 1 or owners[0].entry_id is None:
            raise ValueError('来源图的页签归属不唯一或缺少页签编号')
        tab = owners[0]
    else:
        tab = system_ops._get_tab(tabs, 4)
        if tab.owner != 'root' or tab.type_code != 2 or tab.name != '未分类页签' or (not shared and any((mount['mounted'].count(m.member_id) != 1 for m in tab.members))):
            raise ValueError('未找到可用于此宿主的超限实体图默认页签')
    if mount['mounted'].count(target) != 1:
        raise ValueError('目标图未唯一挂载')
    if any((member.member_id == target for t in tabs for member in t.members)):
        raise ValueError('新图编号已有页签引用')
    records = graph_ops.ng.read_level_table(data)[0].records
    entities = [r.graph_id for r in records if r.header.get(2) == 20000]
    if source and entities.count(source) != 1 or entities.count(target) != 1 or any((m.group != 800 or m.member_id not in entities for m in tab.members)):
        raise ValueError('来源页签应为组号 800、图种 20000 的实体图页签')
    if shared:
        _check_shared_tab(data, tabs, tab, records, target)
    root = system_ops.g.parse_fields(system_ops._payload(data))
    entries = system_ops._field(root, 6).children()
    body = system_ops._field(tab.raw, 3).children()
    member = graph_ops._m(5, graph_ops._v(1, 800), graph_ops._v(2, target))
    entries[tab.index] = system_ops._tab_body(tab, body + [member])
    result, after = system_ops._tab_write(data, tabs, entries)
    expected = tab.members + [system_ops.directory.Member(800, target)]
    if system_ops._get_tab(after, tab.entry_id).members != expected:
        raise ValueError('新图页签读回失败')
    return (result, {'tabId': tab.entry_id, 'group': 800, 'memberId': target, 'sourceGraphId': source})


def apply(data, op):
    if 'registerInGraphTab' in op and graph_ops._mode(data) != 'beyond':
        raise ValueError('仅支持在超限关卡登记实体图页签')
    graph = _expand(op, graph_ops._mode(data))
    created, graph_info = graph_ops.apply(data, graph)
    mounted, mount_info = graph_ops.apply(created, {'op': 'graph.mount', 'entityId': op['entityId'], 'graphId': op['graphId']})
    report = {'graph': graph_info, 'mount': mount_info, 'runtimeVerified': False}
    if 'registerInGraphTab' in op:
        mounted, report['graphTab'] = _register_graph(mounted, op['registerInGraphTab'], mount_info, op.get('allowSharedGraphTab', False))
    return (mounted, report)
