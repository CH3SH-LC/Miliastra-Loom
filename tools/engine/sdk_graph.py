from __future__ import annotations
from collections import defaultdict
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
import math
import chapters
import engine, graph_ops as go
import node_build
import node_build_entry as entry
KINDS = (20000, 20001, 20002, 20007)
SELECTORS = ('typedServer', 'typedClient', 'typedNew', 'typedSignal')


@lru_cache(maxsize=1)
def _structures():
    rows = {}
    for kind, d in entry.STRUCTURE.items():
        key = f'{d}:{kind}'
        spec = go._specs()[key]
        ports = {side: spec[side] for side in ('execIn', 'execOut', 'valueInputs', 'valueOutputs')}
        rows[key] = {'key': key, 'definitionId': d, 'graphKind': kind, 'name': spec['name'], 'ports': ports, 'kernelBinding': 'structural', 'recipe': {'steps': [{}]}}
    return rows


def _lookup(key):
    return chapters.nodes().get(key) or _structures().get(key)


def _client_examples():
    examples = {20001: {'name': '过滤器布尔返回', 'nodes': [{'def': '节点图结束(布尔型)'}, {'def': '逻辑非运算', 'inputs': {'条件': False}}], 'edges': [{'kind': 'data', 'from': [2, '结果'], 'to': [1, '输出结果（布尔型）']}]}, 20002: {'name': '技能开始时通知', 'nodes': [{'def': '节点图开始'}, {'def': '通知服务器节点图', 'inputs': {'字符串1': '技能开始', '字符串2': '示例', '字符串3': '示例'}}], 'edges': [{'from': [1, 0], 'to': [2, 0]}]}, 20007: {'name': '造物状态决策接线示例', 'nodes': [{'def': '按顺序唯一执行'}, {'def': '获取自身当前执行状态'}, {'def': '切换自身执行状态', 'inputs': {'是否执行': True, '自主逻辑参数序号': 1}}], 'edges': [{'from': [1, 0], 'to': [3, 0]}, {'kind': 'data', 'from': [2, 0], 'to': [3, '状态节点图配置ID']}]}}
    scope = {20001: '布尔结果接数据输入 0，返回类型固定为 1000010。', 20002: '从执行出口 0 进入技能流程，通知内容及服务器监听另行配置。', 20007: '仅开放出口 0 直连切换自身执行状态。示例复用当前状态，请按造物配置替换目标。'}
    return [{'key': key, 'name': row['name'], 'graphKind': k, 'usage': scope[k], 'example': {'graphKind': k, **examples[k]}} for key, row in _structures().items() for k in (row['graphKind'],)]


def describe():
    ref = {'oneOf': [{'type': 'integer', 'minimum': 0}, {'type': 'string', 'minLength': 1}]}
    text = {'type': 'string', 'minLength': 1}
    endpoint = {'type': 'array', 'minItems': 2, 'maxItems': 2, 'items': ref, 'description': '[节点 id 或从 1 开始的序号, 端口名或从 0 开始的编号]'}
    node = {'type': 'object', 'required': ['def'], 'additionalProperties': False, 'properties': {'id': text, 'def': ref, 'x': {'type': 'number'}, 'y': {'type': 'number'}, 'inputs': {'type': 'object', 'description': '数据输入端口到常量的映射，泛型传 type、value。'}, 'outputs': {'type': 'object', 'description': '需声明的泛型输出到具体类型的映射。'}, 'signal': text, 'experimental': {'type': 'boolean'}}}
    edge = {'type': 'object', 'required': ['from', 'to'], 'additionalProperties': False, 'properties': {'kind': {'enum': ['exec', 'data'], 'default': 'exec'}, 'from': endpoint, 'to': endpoint}}
    fields = {'name': text, 'graphKind': {'enum': list(KINDS), 'default': 20000}, 'graphId': {'oneOf': [{'type': 'integer', 'minimum': 1}, {'const': 'auto'}]}, 'nodes': {'type': 'array', 'items': node, 'minItems': 1, 'maxItems': 3000}, 'edges': {'type': 'array', 'items': edge}, 'mount': {'type': 'object', 'required': ['entityId'], 'additionalProperties': False, 'properties': {'entityId': {'type': 'integer', 'minimum': 1}}}, 'signals': {'type': 'array', 'items': {'type': 'object', 'required': ['name'], 'properties': {'name': text, 'parameters': {'type': 'array'}, 'op': {'const': 'graph.signal'}}, 'additionalProperties': False}, 'description': '先声明本关尚未定义的服务端信号，允许无参或一个 int 参数。'}, 'structure': {'type': 'object', 'description': '三浮点结构体的 id、name、fields，需空结构目录。'}, 'parameters': {'type': 'array', 'description': '客户端脚本信号参数，按已知配置支持的组合传入。'}, 'deferOutput': {'type': 'boolean', 'description': '4556、4560 未使用数据输出时可延迟选择结构体。'}, 'op': {'const': 'graph.create'}, 'schema': {'const': '7.3'}, **{key: {'type': 'string', 'description': '由节点定义自动推断，复用旧配方时可显式核对。'} for key in SELECTORS}}
    return {'schema': {'type': 'object', 'required': ['name', 'nodes'], 'properties': fields, 'additionalProperties': False}, 'example': {'name': '变量名记录', 'nodes': [{'id': '事件', 'def': '自定义变量变化时', 'outputs': {'3': 'int', '4': 'int'}}, {'id': '日志', 'def': '打印字符串'}], 'edges': [{'from': ['事件', 0], 'to': ['日志', 0]}, {'kind': 'data', 'from': ['事件', '变量名'], 'to': ['日志', '字符串']}]}, 'clientStructures': _client_examples(), 'boundary': ['节点 def 可用中文名、定义编号或 定义编号:图种。没有名称的端口用数字。', 'clientStructures 仅供 graph 使用，起止节点放在 nodes 第一位且唯一。可直接用 example 预编；不与特殊写入器混用。', '输入常量和数据连线二选一。特殊字典、列表、信号与结构体仅接受已有类型和接线组合。', '执行流使用有限循环节点，跳出循环接专用端口。含待编辑器绑定节点的图不允许直接挂载。', '只创建新图。省略 mount 时不挂载。技能、过滤器与造物图需由相应系统引用。', '写出关卡须指定工程内底档及新文件名。编译与回读不验证游戏运行效果。']}


def _keys(obj, where, required, allowed):
    if not isinstance(obj, dict) or any((not isinstance(k, str) for k in obj)):
        raise ValueError(f'{where} 应为 JSON 对象')
    missing, extra = (set(required) - obj.keys(), obj.keys() - set(allowed))
    if missing or extra:
        raise ValueError(f'{where} 缺少字段 {sorted(missing)}，未知字段 {sorted(extra)}')


@lru_cache(maxsize=1)
def _names():
    names = defaultdict(list)
    for source in (chapters.nodes(), _structures()):
        for key, row in source.items():
            names[row['graphKind'], row['name']].append(key)
    return names


def _definition(value, kind, pos):
    key = str(value)
    if type(value) not in (int, str) or not key.strip():
        raise ValueError(f'节点 {pos} 的 def 需要节点名、编号或 编号:图种')
    if key.isascii() and key.isdecimal():
        key = f'{key}:{kind}'
    elif not _lookup(key):
        candidates = _names().get((kind, key), [])
        if len(candidates) != 1:
            options = candidates or [k for source in (chapters.nodes(), _structures()) for k, row in source.items() if row['name'] == key]
            raise ValueError(f'节点 {pos} 无法在图种 {kind} 唯一确定 {value!r}，可选键 {options}')
        key = candidates[0]
    row = _lookup(key)
    if row is None or row['graphKind'] != kind:
        raise ValueError(f'节点 {pos} 定义 {value!r} 不属于图种 {kind}')
    return row


def _selector(rows, spec):
    flags = set()
    current = False
    for row in rows:
        op = row['recipe']['steps'][-1]
        flags.update(((k, op[k]) for k in SELECTORS if k in op))
        current |= op.get('schema') == '7.3'
    if ('typedServer', 'nameplates-v1') in flags:
        flags.discard(('typedServer', 'int-bindings-v1'))
    if flags & {('typedServer', 'message-queue-v1'), ('typedNew', '7.3')}:
        flags.discard(('typedServer', 'float-struct-v1'))
    if len(flags) > 1:
        raise ValueError(f'特殊类型写入方式不能混用 {sorted(flags)}，请拆图，或按节点接口的配方接线')
    route = dict(flags)
    for key in SELECTORS:
        if key in spec and (key not in route or spec[key] != route[key]):
            raise ValueError(f'{key} 与本图节点不符，推断的类型参数为 {route}')
    if 'schema' in spec and spec['schema'] != '7.3':
        raise ValueError('仅支持 7.3 端口定义')
    if current or 'schema' in spec:
        route['schema'] = '7.3'
    return route


def _aliases(row, side, node, spec):
    ports = row['ports'][side]
    if isinstance(ports, dict):
        ports = ports['ports']
    names = defaultdict(set)
    for pin in ports:
        if pin.get('name'):
            names[pin['name']].add(pin['index'])
    d = row['definitionId']
    if 'structure' in spec and (d in (300002, 300004, 200160, 200236) and side == 'valueInputs' or (d in (300003, 200161, 200237) and side == 'valueOutputs')):
        for i, field in enumerate(spec['structure'].get('fields', [])):
            if isinstance(field, dict) and isinstance(field.get('name'), str):
                names[field['name']].add(2 * i + 1 if d == 300004 else i)
    if d == 300001 and side == 'valueOutputs':
        for signal in spec.get('signals', []):
            if signal['name'] == node.get('signal'):
                for p in signal.get('parameters', []):
                    if isinstance(p, dict) and isinstance(p.get('name'), str):
                        names[p['name']].add(3)
    return names


def _pin(value, row, side, node, spec):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal() and (str(int(value)) == value):
        return int(value)
    names = _aliases(row, side, node, spec)
    matches = names.get(value, ()) if isinstance(value, str) else ()
    if len(matches) != 1:
        options = {name: sorted(values) for name, values in names.items()}
        raise ValueError(f"{row['key']} {side} 端口 {value!r} 无法唯一解析，使用编号或名称 {options}")
    return next(iter(matches))


def _nodes(spec, kind):
    raw = spec['nodes']
    if not isinstance(raw, list) or not 1 <= len(raw) <= 3000:
        raise ValueError('nodes 需要 1 至 3000 个节点')
    rows, nodes, labels = ([], [], {})
    for pos, item in enumerate(raw, 1):
        _keys(item, f'节点 {pos}', ('def',), ('def', 'id', 'x', 'y', 'inputs', 'outputs', 'signal', 'experimental'))
        row = _definition(item['def'], kind, pos)
        rows.append(row)
        node = {k: v for k, v in item.items() if k not in ('id', 'inputs', 'outputs')}
        node['def'] = row['definitionId']
        if 'id' in item:
            label = item['id']
            if not isinstance(label, str) or not label.strip() or label.strip() != label or ('\x00' in label) or (label in labels):
                raise ValueError(f'节点 {pos} 需要非空、唯一且无首尾空白的 id 字符串')
            labels[label] = pos
        for arg, side in (('inputs', 'valueInputs'), ('outputs', 'valueOutputs')):
            if arg not in item:
                continue
            if not isinstance(item[arg], dict):
                raise ValueError(f'节点 {pos} 的 {arg} 应为端口映射')
            pins = {}
            for key, value in item[arg].items():
                port = str(_pin(key, row, side, node, spec))
                if port in pins:
                    raise ValueError(f'节点 {pos} 重复设置 {arg} 端口 {port}')
                pins[port] = value
            node[arg] = pins
        node_build.fill_named(node, kind)
        if kind == 20001 and node['def'] == entry.STRUCTURE[kind]:
            pins = node.setdefault('inputs', {})
            if '0' in pins:
                raise ValueError('过滤器输出结果须连接布尔数据线，请参照 clientStructures 示例')
            if type(pins.setdefault('1', entry.FILTER_TYPE)) is not int or pins['1'] != entry.FILTER_TYPE:
                raise ValueError('过滤器返回类型固定为布尔型 1000010')
        nodes.append(node)
        if all((str(p['index']) in node.get('inputs', {}) for p in row['ports']['valueInputs'])):
            node_build.check_domains(node)
    return (rows, nodes, labels)


def _edges(spec, rows, nodes, labels):
    edges = spec.get('edges', [])
    if not isinstance(edges, list):
        raise ValueError('edges 应为连线列表')
    result, seen, driven = ([], set(), set())
    dependency = {'data': TopologicalSorter(), 'exec': TopologicalSorter()}
    for i, item in enumerate(edges, 1):
        _keys(item, f'连线 {i}', ('from', 'to'), ('from', 'to', 'kind'))
        style = item.get('kind', 'exec')
        if style not in ('exec', 'data'):
            raise ValueError(f'连线 {i} 的 kind 需要 exec 或 data')
        edge = {'kind': style}
        sides = ('execOut', 'execIn') if style == 'exec' else ('valueOutputs', 'valueInputs')
        for end, side in zip(('from', 'to'), sides):
            pair = item[end]
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValueError(f'连线 {i} 的 {end} 需要 [节点序号或 id, 端口号或名称]')
            ref, key = pair
            pos = labels.get(ref) if isinstance(ref, str) else ref
            if type(pos) is not int or not 1 <= pos <= len(rows):
                raise ValueError(f'连线 {i} 引用了不存在的节点 {ref!r}')
            port = _pin(key, rows[pos - 1], side, nodes[pos - 1], spec)
            edge[end] = [pos, port]
        a, x = edge['from']
        b, y = edge['to']
        line = (style, a, x, b, y)
        if line in seen or a == b:
            raise ValueError(f'连线 {i} 重复或连接节点自身')
        seen.add(line)
        if style == 'data':
            if (b, y) in driven or str(y) in nodes[b - 1].get('inputs', {}):
                raise ValueError(f'节点 {b} 的数据输入 {y} 已有常量或连线')
            driven.add((b, y))
            dependency[style].add(b, a)
        else:
            leave = nodes[a - 1]['def'] in (6, 200080)
            inlet = nodes[b - 1]['def'] in (5, 509, 200079) and y == 1
            if leave != inlet:
                raise ValueError(f'执行线 {i} 应由跳出循环节点连接到循环的跳出循环端口')
            if not inlet:
                dependency[style].add(b, a)
        result.append(edge)
    for style, sorter in dependency.items():
        try:
            sorter.prepare()
        except CycleError as exc:
            raise ValueError(f'{style} 连线构成循环依赖 {exc.args[1]}，请使用有限循环节点') from exc
    return result


def _normalize(spec):
    _keys(spec, 'spec', ('name', 'nodes'), describe()['schema']['properties'])
    kind = spec.get('graphKind', 20000)
    if type(kind) is not int or kind not in KINDS or spec.get('op', 'graph.create') != 'graph.create':
        raise ValueError('graph 仅接受超限的 graph.create，graphKind 可选 20000、20001、20002、20007')
    name = spec['name']
    if not isinstance(name, str) or not name.strip() or '\x00' in name:
        raise ValueError('name 需要非空图名')
    gid = spec.get('graphId', 'auto')
    low = 1073741825 if kind == 20000 else 1082130433
    if gid != 'auto' and (type(gid) is not int or not low <= gid <= low + 4194302):
        raise ValueError(f'graphId 需要 auto 或 {low} 至 {low + 4194302} 的整数')
    if 'structure' in spec and (not isinstance(spec['structure'], dict) or not isinstance(spec['structure'].get('fields'), list)):
        raise ValueError('structure 需要带 fields 列表的结构体声明')
    if not isinstance(spec.get('signals', []), list):
        raise ValueError('signals 需要信号声明列表')
    steps = []
    for signal in spec.get('signals', []):
        _keys(signal, '信号声明', ('name',), ('name', 'parameters', 'op'))
        if kind != 20000 or signal.get('op', 'graph.signal') != 'graph.signal' or (not isinstance(signal.get('parameters', []), list)):
            raise ValueError('signals 只接受 20000 图的 graph.signal 声明')
        steps.append({'op': 'graph.signal', **signal})
    rows, nodes, labels = _nodes(spec, kind)
    edges = _edges(spec, rows, nodes, labels)
    op = {'op': 'graph.create', 'name': name, 'graphKind': kind, 'graphId': gid, 'nodes': nodes, 'edges': edges, **_selector(rows, spec)}
    op.update({k: spec[k] for k in ('structure', 'parameters', 'deferOutput') if k in spec})
    if any((row['key'] in _structures() for row in rows)):
        if any((key in op for key in (*SELECTORS, 'structure', 'parameters', 'deferOutput'))):
            raise ValueError('客户端起止节点暂不支持与特殊写入器组合')
        op.update(typedClient=entry.VERSION, clientStructure=True, schema='7.3')
    steps.append(op)
    if 'mount' in spec:
        pending = sorted({row['key'] for row in rows if row['kernelBinding'] == 'pending-editor'})
        if pending:
            raise ValueError(f'节点 {pending} 须先经编辑器绑定，禁止直接挂载')
        _keys(spec['mount'], 'mount', ('entityId',), ('entityId',))
        entity = spec['mount']['entityId']
        if kind != 20000 or type(entity) is not int or entity <= 0:
            raise ValueError('mount 仅支持 20000 图和本关实体正整数 entityId')
        steps.append({'op': 'graph.mount', 'graphId': gid, 'entityId': entity})
    return (op, steps, rows, labels)


def graph(spec, *, base=None, baseSha256=None, out=None):
    import sdk_nodes
    op, steps, rows, labels = _normalize(spec)
    source = sdk_nodes.prepare(base=base, baseSha256=baseSha256, out=out)
    kind = op['graphKind']
    if op['graphId'] == 'auto':
        gid = sdk_nodes.next_graph_id(source['base'], kind)
        for step in steps:
            if 'graphId' in step:
                step['graphId'] = gid
    recipe = engine.load_spec(inline=chapters.compact({**source, 'steps': steps}))
    try:
        result = engine.compile_level(recipe, output=str(out) if out is not None else None)
    except engine.EngineError as exc:
        if exc.info.get('op') == 'graph.create' and any((key in op for key in SELECTORS)):
            raise ValueError(f'此特殊类型组合无法编译，请核对节点接口的输入与接线限制。{exc}') from exc
        raise
    warnings = [warning for row in rows for warning in row.get('warnings', [])]
    warnings.extend(entry.client_warning(kind, [row['definitionId'] for row in rows]))
    incoming = {e['to'][0] for e in op['edges'] if e['kind'] == 'exec'}
    unconnected = [i for i, row in enumerate(rows, 1) if row['ports']['execIn']['count'] and i not in incoming]
    if unconnected:
        warnings.append(f'节点 {unconnected} 没有执行入口，需接入触发链。')
    if 'mount' not in spec:
        warnings.append('图已编译，未挂载。按图种配置宿主、技能、过滤器或造物的引用。')
    warnings.append('仅检查本关副本。请另行核对跨关编号冲突。')
    pending = list(dict.fromkeys((row['key'] for row in rows if row['kernelBinding'] == 'pending-editor')))
    readback = next((step['readback'] for step in result['steps'] if step['op'] == 'graph.create'))
    return {**result, 'ok': True, 'artifact': 'gil', 'runtimeVerified': False, 'nativeCalled': False, 'name': op['name'], 'build': result, 'readback': readback, 'out': result['output'], 'graphId': op['graphId'], 'graphKind': kind, 'nodeIds': labels, 'variants': [row['key'] for row in rows], 'editorPending': bool(pending), 'editorPendingVariants': pending, 'warnings': list(dict.fromkeys(warnings)), 'recipe': recipe}
_ROLES = {20000: {1001: 300000, 1002: 300001, 1003: 300002, 1004: 300003, 1005: 300004, 1006: 300005},
 20001: {1003: 200160, 1004: 200161},
 20002: {1001: 200124, 1003: 200160, 1004: 200161},
 20007: {1003: 200236, 1004: 200237}}
_DECODE_ERRORS = (ValueError, TypeError, IndexError, KeyError, OverflowError)


def _declarations(data, kind, warnings):
    result = {}
    for block in go._table(data):
        if block.number != 2:
            continue
        try:
            body = go.dv.msg(block.children(), 1)
            reference = go.dv.msg(go.dv.msg(body, 4), 1)
            if go.dv.num(reference, 2) != kind:
                continue
            uid = go.dv.num(reference, 5)
            meta = go.dv.msg(body, 107)
            role = go.dv.num(meta, 1)
            ports = {3: {}, 4: {}}
            for field in body:
                if field.number not in (102, 103):
                    continue
                pin = field.children()
                if not any((t.number == 3 for t in pin)):
                    continue
                side, index = go.edges._signature(go.dv.msg(pin, 3))
                if side in ports:
                    name = go._string(pin, 1) if any((t.number == 1 for t in pin)) else ''
                    ports[side][index] = {'index': index, 'name': name}
            entry = {'definitionId': _ROLES.get(kind, {}).get(role), 'role': role, 'name': go._string(body, 200), 'ports': ports}
            if role in (1001, 1002, 1006):
                payload = go.dv.msg(meta, {1001: 101, 1002: 102, 1006: 108}[role])
                if any((t.number == 1 and t.wire_type == 2 for t in payload)):
                    entry['signal'] = go._string(payload, 1)
            if uid in result:
                warnings.append(f'动态定义 {uid} 重复，按未知定义处理。')
                result[uid] = {}
            else:
                result[uid] = entry
        except _DECODE_ERRORS as exc:
            warnings.append(f'存在无法解析的动态声明，未推断其类型。{exc}')
    return result


def _port_index(row, declaration, side):
    group = 'valueInputs' if side == 3 else 'valueOutputs'
    metadata = ('name', 'index', 'type', 'storageType', 'rawType', 'semanticType', 'typeEvidence')
    result = {p['index']: {k: p[k] for k in metadata if k in p} for p in (row['ports'][group] if row else [])}
    for index, pin in declaration.get('ports', {}).get(side, {}).items():
        result[index] = {**result.get(index, {}), **pin}
    return result


def _read_input(node, kind, row, index, pin, value, dynamic):
    entry = {'editable': False, 'source': 'constant'}
    if value is not None and (not value.explicit):
        return {**entry, 'source': 'declaration', 'reason': '仅有类型声明'}
    try:
        literal = go._read_constant(node, kind, index)
    except _DECODE_ERRORS:
        if row and row['recipe']['steps'][-1].get('schema') == '7.3':
            import graph73_delta
            token = go._schema.set(graph73_delta._schema())
            try:
                literal = go._read_constant(node, kind, index)
            except _DECODE_ERRORS:
                literal = None
            finally:
                go._schema.reset(token)
            if literal is not None:
                return {**entry, 'value': literal, 'reason': '7.3 专用端口，请用对应节点接口重建'}
        if value is None:
            return {**entry, 'source': 'unknown', 'reason': '无可识别常量或仅有类型声明'}
        literal = value.value
        if value.storage == 2 and type(literal) is int and (literal >= 1 << 63):
            literal -= 1 << 64
    if value is not None and value.server_param_type == (4 if kind == 20000 else 5) and (value.storage == 6) and (literal in (0, 1)):
        literal = bool(literal)
    if isinstance(literal, float) and (not math.isfinite(literal)):
        return {**entry, 'source': 'unknown', 'reason': '非有限数值'}
    entry['value'] = literal
    if dynamic or not row:
        return {**entry, 'reason': '动态或未知定义仅供读取'}
    if row['kernelBinding'] == 'pending-editor':
        return {**entry, 'reason': '须在编辑器完成绑定'}
    if kind == 20000 and index == 0 and (node.definition_id in node_build.NAMED_CONSTANTS):
        expected = node_build.named_constant(node.definition_id)
        return {**entry, 'reason': '编辑器定义的命名常量，只允许修复为标准值', 'fixedValue': expected, 'needsRepair': literal != expected}
    try:
        hint = go.input_hint(node.definition_id, kind, index)
        slot = hint['literal']
        entry['literal'] = slot
        label = next((p.get('name') for p in row['ports']['valueInputs'] if p['index'] == index), '')
        if (label or '').casefold() == 'count':
            return {**entry, 'reason': '动态端口数量须与实际接线和成员数一致，请重建该节点'}
        if 'requiredValue' in hint or len(hint.get('options', [])) == 1 or (node.definition_id, index) in node_build.OPERATORS or (label == 'op'):
            return {**entry, 'reason': '固定运算符、形状或唯一合法选项'}
        if slot == 'generic':
            return {**entry, 'reason': '泛型输入须保留专用声明，请用对应节点接口重建'}
        if slot == 'bool' and literal in (0, 1):
            entry['value'] = bool(literal)
        encoded, _ = go._constant(node.definition_id, kind, index, entry['value'])
        if encoded != pin:
            return {**entry, 'reason': '原端口含扩展信息或不同版本声明'}
    except _DECODE_ERRORS:
        return {**entry, 'reason': 'graph.set_input 不支持此端口的编码'}
    entry['editable'] = True
    return entry


def _schema_for(record, warnings):
    if not any((row and row['recipe']['steps'][-1].get('schema') == '7.3' for row in (chapters.nodes().get(f'{node.definition_id}:{record.header.get(2)}') for node in record.nodes))):
        return None
    import graph73_delta
    schema = graph73_delta._schema()
    token = go._schema.set(schema)
    try:
        graph73_delta._verify(record, schema)
        return schema
    except _DECODE_ERRORS:
        warnings.append('本图未通过完整的 7.3 端口核对，仅开放原编码能够逐字节复现的常量。')
        return None
    finally:
        go._schema.reset(token)


def inspect_graph(base, graphId):
    import sdk_nodes
    if base is None or type(graphId) is not int or graphId <= 0:
        raise ValueError('inspect_graph 需要工程内 base 和正整数 graphId')
    source = sdk_nodes.prepare(base=base)
    path = engine.project_path(source['base'], '.gil')
    data = path.read_bytes()
    if chapters.digest(data) != source['baseSha256']:
        raise ValueError('读取期间关卡副本发生变化')
    level, entities, table = engine._read(data)
    record = next((r for r in table.records if r.graph_id == graphId), None)
    if record is None:
        raise ValueError(f'本关没有编号为 {graphId} 的节点图')
    kind = record.header.get(2)
    warnings, nodes, edges = ([], [], [])
    pending, unknown = ([], [])
    declarations = _declarations(data, kind, warnings)
    schema = _schema_for(record, warnings)
    drivers = defaultdict(lambda: defaultdict(list))
    for node in record.nodes:
        for edge in go.edges.parse_connections(node):
            style = {'data': 'data', 'execution': 'exec'}.get(edge.direction, 'unknown')
            a, b = ([edge.source_node, edge.source_index], [edge.target_node, edge.target_index])
            if edge.target_kind == 3:
                drivers[b[0]][b[1]].append(a)
            if not edge.signature_mirrored or style == 'unknown':
                warnings.append(f'连线 {a} → {b} 的方向或镜像签名不规范。')
            edges.append({'kind': style, 'from': a, 'to': b})
    editable = 0
    for node in record.nodes:
        uid = node.definition_id
        dynamic = uid in declarations
        declaration = declarations.get(uid, {})
        definition = declaration.get('definitionId') if dynamic else uid
        row = _lookup(f'{definition}:{kind}')
        if not row:
            unknown.append(uid)
        needs_editor = bool(row and row['kernelBinding'] == 'pending-editor')
        if needs_editor:
            pending.append(row['key'])
        inputs = _port_index(row, declaration, 3)
        outputs = _port_index(row, declaration, 4)
        pins = defaultdict(list)
        for field in node.fields:
            if field.number != 4:
                continue
            try:
                side, index = go._pin_key(field)
            except _DECODE_ERRORS:
                warnings.append(f'节点 {node.index} 有未知端口签名。')
                continue
            if side == 3:
                pins[index].append(field)
            if side == 4:
                outputs.setdefault(index, {'index': index, 'name': ''})
        values = {v.port_index: v for v in go.edges.parse_values(node)}
        for index in sorted(set(inputs) | pins.keys() | drivers[node.index].keys()):
            pin = inputs.setdefault(index, {'index': index, 'name': ''})
            pin.update(editable=False)
            if index in drivers[node.index]:
                links = drivers[node.index][index]
                pin.update(source='edge', drivers=links, reason='输入由数据线驱动')
                if len(links) == 1:
                    pin['from'] = links[0]
            elif index not in pins:
                pin.update(source='absent', reason='原图未存储此输入')
            elif len(pins[index]) != 1:
                pin.update(source='unknown', reason='原图有重复端口')
            else:
                token = go._schema.set(schema)
                try:
                    pin.update(_read_input(node, kind, row, index, pins[index][0], values.get(index), dynamic))
                finally:
                    go._schema.reset(token)
            if pin['editable']:
                editable += 1
                pin['request'] = {'op': 'call', 'key': 'graph.set_input', **source, 'params': {'graphId': graphId, 'nodeId': node.index, 'index': index, 'value': pin['value']}}
                if schema is not None:
                    pin['request']['params']['schema'] = '7.3'
            if pin.get('needsRepair'):
                warnings.append(f'节点 {node.index} 的常量与名称不符，请核对后使用 repairRequest 修复。')
                pin['repairRequest'] = {'op': 'call', 'key': 'graph.set_input', **source, 'params': {'graphId': graphId, 'nodeId': node.index, 'index': index, 'value': pin['fixedValue']}}
        item = {'id': node.index, 'def': uid, 'definitionId': definition, 'key': row['key'] if row else None, 'dynamic': dynamic, 'name': declaration.get('name') or (row['name'] if row else f'未知定义 {uid}'), 'x': node.x or 0, 'y': node.y or 0, 'editorPending': needs_editor, 'unknown': row is None, 'inputs': [inputs[i] for i in sorted(inputs)], 'outputs': [outputs[i] for i in sorted(outputs)]}
        if 'signal' in declaration:
            item['signal'] = declaration['signal']
        if row and row['key'] in _structures():
            item['clientStructure'] = True
        nodes.append(item)
    warnings.extend(entry.client_warning(kind, [item['definitionId'] for item in nodes]))
    if path.read_bytes() != data:
        raise ValueError('读取期间关卡副本发生变化')
    return {'ok': True, **source, 'levelId': level.level_id, 'graphId': graphId, 'graphKind': kind, 'name': record.name, 'nodes': nodes, 'edges': edges, 'editableCount': editable, 'mountedOn': [e.entity_id for e in entities if graphId in (engine._mounts(e) or [])], 'editorPending': bool(pending), 'editorPendingVariants': list(dict.fromkeys(pending)), 'unknown': bool(unknown), 'unknownDefinitions': list(dict.fromkeys(unknown)), 'warnings': list(dict.fromkeys(warnings)), 'runtimeVerified': False, 'usage': '将可改输入的 request.params.value 改为新值，另设 request.out 为未占用的 .gil 路径。'}
