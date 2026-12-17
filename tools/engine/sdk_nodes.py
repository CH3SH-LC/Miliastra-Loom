from __future__ import annotations
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
import chapters as catalog
from chapters import compact, demand
import engine, graph_ops


@lru_cache(maxsize=16)
def _index(base, digest):
    path = engine.project_path(base, '.gil')
    data = path.read_bytes()
    demand(catalog.digest(data) == digest, '读取期间底档发生变化')
    level, _, table = engine._read(data)
    report = engine._check(path, path, None)
    demand(report['mode'] == 'beyond', '仅支持超限模式底档')
    return frozenset([level.level_id, *table.graph_ids])


def prepare(base=None, baseSha256=None, out=None):
    demand(base is not None, '写入新副本须指定 base')
    path = engine.project_path(str(base), '.gil')
    if out is not None:
        engine.project_path(str(out), '.gil', output=True)
    digest = catalog.digest(path.read_bytes())
    if baseSha256 is not None:
        demand(isinstance(baseSha256, str) and digest == baseSha256.lower(), 'BASE_SHA_MISMATCH 底档摘要与 baseSha256 不符')
    name = catalog.rel(path)
    _index(name, digest)
    return {'base': name, 'baseSha256': digest}


def next_graph_id(base, kind):
    demand(type(kind) is int and kind in (20000, 20001, 20002, 20007), '未知超限图类型')
    path = engine.project_path(str(base), '.gil')
    used = _index(catalog.rel(path), catalog.digest(path.read_bytes()))
    start, end = (1073807360, 1077936128) if kind == 20000 else (1082130433, 1086324736)
    for key in range(start, end):
        if key not in used:
            return key
    raise ValueError('没有可用图号')


def _row(key):
    row = catalog.nodes().get(key)
    demand(row, f'找不到超限节点变体 {key}')
    return row


def _slots(row):
    values = row['example']['sets']
    ports = {p['slot']: p for p in row['inputs'] if p['slot'] in values}
    demand(ports.keys() == values.keys(), f"{row['key']} 端口表与可编译常量不一致")
    names = defaultdict(set)
    for slot, port in ports.items():
        if port['definitionId'] != row['definitionId']:
            continue
        names[str(port['index'])].add(slot)
        if port['name'] and (not port['name'].isdecimal()):
            names[port['name']].add(slot)
    return (ports, {k: next(iter(v)) for k, v in names.items() if len(v) == 1})


def _special(op):
    extra = {}
    if 'structure' in op:
        extra['structure'] = op['structure']
    for node in op['nodes']:
        if 'signal' in node:
            extra['signal'] = node['signal']
    return extra


def _enum(port, old):
    if isinstance(old, dict) and old.get('type') == 'enum':
        return catalog.enum_groups().get(str(old['group']), {}).get('options', [])
    return (port.get('enum') or {}).get('options', [])


def _shape(port, old):
    raw = old.get('value', next(iter(old.values()))) if isinstance(old, dict) else old
    kind = {int: 'integer', float: 'number', bool: 'boolean', str: 'string', list: 'array'}[type(raw)]
    if port['format'] == 'float':
        kind = 'number'
    schema = {'type': kind, 'description': f"{port['name']} · {port['format']} · {port['slot']}", 'examples': [raw]}
    options = _enum(port, old)
    if options:
        if kind != 'boolean':
            schema['enum'] = [v['value'] for v in options]
        schema['x-options'] = options
    if kind == 'array' and 'vector3' in old:
        schema.update(minItems=3, maxItems=3, items={'type': 'number'})
    if isinstance(old, dict):
        schema = {'oneOf': [schema, {'type': 'object', 'examples': [old], 'required': list(old)}]}
    if options:
        schema = {'anyOf': [schema, {'type': 'string', 'enum': [v['name'] for v in options]}]}
    return schema


def describe(key):
    row = _row(key)
    ports, aliases = _slots(row)
    values = row['example']['sets']
    op = row['recipe']['steps'][-1]
    extra = _special(op)
    shapes = {slot: _shape(port, values[slot]) for slot, port in ports.items()}
    obj = {'type': 'object', 'additionalProperties': False}
    text = {'type': 'string', 'minLength': 1}
    props = {'name': text, 'graphId': {'type': 'integer', 'description': '省略时自动避开本关已有图号'}, 'inputs': {**obj, 'description': '目标节点的常量输入，按名称或从零开始的实际端口号填写', 'properties': {k: shapes[slot] for k, slot in aliases.items()}}, 'sets': {**obj, 'description': '按 节点序号.端口号 指定目标或上游常量', 'properties': shapes}}
    if row['graphKind'] == 20000 and row['kernelBinding'] != 'pending-editor':
        props['mount'] = {**obj, 'required': ['entityId'], 'properties': {'entityId': {'type': 'integer', 'minimum': 1}}}
    if row.get('entry'):
        props['entry'] = {'type': 'boolean', 'description': row['entry']['note']}
        if row['entry']['kind'] == 'guarded':
            props['enable'] = {'type': 'boolean', 'description': '配合 entry=true 开启执行分支'}
    if row.get('equivalent'):
        props['equivalent'] = {'type': 'boolean', 'description': '严格比较再取反，从 2.0 读取结果'}
    if 'signal' in extra:
        props['signal'] = {**text, 'description': '按名称登记或复用同一签名的信号'}
    if 'structure' in extra:
        field = {**obj, 'required': ['name', 'default'], 'properties': {'name': text, 'default': {'type': 'number'}}}
        props['structure'] = {**obj, 'required': ['id', 'name', 'fields'], 'properties': {'id': {'type': 'integer'}, 'name': text, 'fields': {'type': 'array', 'minItems': 3, 'maxItems': 3, 'items': field}}}
    fields = ('key', 'name', 'purpose', 'definitionId', 'graphKind', 'ports', 'inputs', 'adapt', 'entry', 'limits', 'kernelBinding', 'warnings', 'source', 'revision', 'recipe')
    result = {k: row.get(k) for k in fields}
    result.update(schema={**obj, 'properties': props}, aliases=aliases, example={'sets': values, **extra}, requiredForOutput={'sets': [s for s in row['adapt'] if s in values], 'params': list(extra)}, editorPending=row['kernelBinding'] == 'pending-editor', runtimeVerified=False)
    return deepcopy(result)


def _literal(port, old, value):
    slot = port['slot']
    if isinstance(value, dict):
        demand(isinstance(old, dict) and value.keys() == old.keys(), f'{slot} 常量对象字段不符')
        if 'type' in old:
            demand(value['type'] == old['type'] and value.get('group') == old.get('group'), f'{slot} 不能单独切换泛型或枚举组')
    wrap = ('value' if 'type' in old else next(iter(old))) if isinstance(old, dict) else None
    raw = value[wrap] if isinstance(value, dict) else value
    exemplar = old[wrap] if wrap else old
    options = _enum(port, old)
    if options and isinstance(raw, str):
        matches = [o['value'] for o in options if raw in (o['name'], o['name'].split('_', 1)[-1])]
        demand(len(matches) == 1, f'{slot} 枚举名不存在或不唯一')
        raw = bool(matches[0]) if type(exemplar) is bool else matches[0]
    if options:
        demand(raw in [v['value'] for v in options], f'{slot} 枚举值不在本端口选项中')
    if port['format'] == 'float':
        demand(type(raw) in (int, float), f'{slot} 需要数字')
        raw = float(raw)
    else:
        demand(type(raw) is type(exemplar), f"{slot} 期望 {port['format']}，请参考 describe")
    if wrap == 'vector3':
        demand(len(raw) == 3 and all((type(x) in (int, float) for x in raw)), f'{slot} 需要三个坐标')
    if port['format'] in ('int-list', 'float-list'):
        kinds = (int,) if port['format'] == 'int-list' else (int, float)
        demand(all((type(x) in kinds for x in raw)), f'{slot} 列表成员类型不符')
    return {**old, wrap: raw} if wrap else raw


def _overrides(row, params):
    ports, aliases = _slots(row)
    values = row['example']['sets']
    changes = {}
    for mapping in ('inputs', 'sets'):
        bindings = params.get(mapping, {})
        demand(isinstance(bindings, dict), mapping + ' 必须是对象')
        for name, value in bindings.items():
            demand(type(name) in (int, str), '端口键须为名称或序号')
            slot = aliases.get(str(name)) if mapping == 'inputs' else str(name)
            demand(slot in ports, f'{mapping}.{name} 不是唯一可写常量。数据线请用 graph，上游请用 sets')
            demand(slot not in changes, f'{slot} 重复赋值')
            changes[slot] = _literal(ports[slot], values[slot], value)
    pairs = defaultdict(dict)
    for slot, port in ports.items():
        if port['name'] in ('键列表', '值列表'):
            pairs[port['node']][port['name']] = changes.get(slot, values[slot])
    for fields in pairs.values():
        if len(fields) == 2 and all((isinstance(v, dict) and isinstance(v.get('value'), list) for v in fields.values())):
            keys, vals = (fields['键列表']['value'], fields['值列表']['value'])
            demand(len(keys) == len(vals) == len({compact(v) for v in keys}), '键和值列表须等长且每个键唯一')
    return changes


def _signal(recipe, op, name):
    demand(isinstance(name, str) and name.strip(), 'signal 需要非空信号名')
    for node in op['nodes']:
        if 'signal' in node:
            node['signal'] = name
    if recipe['steps'][0]['op'] == 'graph.signal':
        signals = graph_ops.inspect_signals(engine.project_path(recipe['base'], '.gil').read_bytes())
        demand(isinstance(signals, list), f'无法核实已有信号表 {signals}')
        registered = next((s for s in signals if s['name'] == name), None)
        if registered:
            demand(registered['parameterCount'] == 0, '已有信号签名不符，须使用无参信号')
            recipe['steps'].pop(0)
        else:
            recipe['steps'][0]['name'] = name


def call(key, params=None, *, base=None, baseSha256=None, out=None):
    params = {} if params is None else params
    demand(isinstance(params, dict), 'params 必须是对象')
    row = _row(key)
    allowed = describe(key)['schema']['properties']
    unknown = params.keys() - allowed.keys()
    demand(not unknown, f'{key} 不支持参数 {list(unknown)}，请先 describe')
    for flag in ('entry', 'enable', 'equivalent'):
        demand(type(params.get(flag, False)) is bool, f'{flag} 需要布尔值')
    entry, enable = (params.get('entry', False), params.get('enable', False))
    demand(not enable or entry, 'enable 需要同时开启 entry')
    equivalent = params.get('equivalent', False)
    changes = _overrides(row, params)
    spec = prepare(base, baseSha256, out)
    if equivalent:
        import node_build
        recipe = {**spec, 'steps': node_build.equivalent(key)['steps']}
    else:
        recipe = {**spec, 'steps': deepcopy(row['recipe']['steps'])}
    op = recipe['steps'][-1]
    special = _special(op)
    pending = [s for s in row['adapt'] if s in row['example']['sets'] and s not in changes]
    pending.extend((k for k in special if k not in params))
    demand(out is None or not pending, f'写出前须提供这些引用 {pending}')
    if out is None and 'structure' in pending:
        op['structure']['id'] = (16448 << 16) + 1
    if out is None and key == '75:20000' and ('1.0' in pending):
        import world_ops
        data = engine.project_path(spec['base'], '.gil').read_bytes()
        records = engine._read(data)[1]
        target = next((r.entity_id for r in records if not world_ops.inspect_object(r)['static']), None)
        demand(target is not None, '此关没有可预编的非静态实体，请先配置 1.0')
        changes['1.0'] = target
    name = params.get('name', op['name'])
    demand(isinstance(name, str) and name.strip() and ('\x00' not in name), 'name 需要有效图名')
    kind = op['graphKind']
    graph_id = params['graphId'] if 'graphId' in params else next_graph_id(spec['base'], kind)
    lo = 1073741824 if kind == 20000 else 1082130432
    demand(type(graph_id) is int and lo < graph_id < lo + 4194304, 'graphId 不在当前图种允许范围')
    op.update(name=name, graphId=graph_id)
    for slot, value in changes.items():
        pos, pin = slot.split('.')
        op['nodes'][int(pos) - 1]['inputs'][pin] = value
    if 'signal' in special:
        _signal(recipe, op, params.get('signal', special['signal']))
    if 'structure' in params:
        op['structure'] = deepcopy(params['structure'])
    entry_kind = (row.get('entry') or {}).get('kind')
    if entry and entry_kind == 'guarded':
        import node_build_entry
        recipe = node_build_entry.wrap(recipe, enabled=enable)
    if 'mount' in params:
        mount = params['mount']
        demand(isinstance(mount, dict) and mount.keys() == {'entityId'} and (type(mount['entityId']) is int) and (mount['entityId'] > 0), 'mount 需要本关具有节点图组件的实体 {entityId: 正整数}')
        recipe['steps'].append({'op': 'graph.mount', 'graphId': graph_id, **mount})
    recipe = engine.load_spec(inline=compact(recipe))
    build = engine.compile_level(recipe, output=str(out) if out is not None else None)
    readback = next((s['readback'] for s in build['steps'] if s['op'] == 'graph.create'))
    warnings = list(row['warnings'])
    if kind != 20000 and (not (entry and entry_kind == 'guarded')):
        import node_build_entry
        warnings.extend(node_build_entry.client_warning(kind, [n['def'] for n in op['nodes']]))
    if pending:
        warnings.append('沿用模板中未替换的引用，请核对 needsAdaptation 和宿主')
    result = dict(ok=True, key=key, nodeName=row['name'], name=name, graphId=graph_id, graphKind=kind, **spec, out=build['output'], sha256=build['sha256'], recipe=recipe, build=build, readback=readback, changes=changes, needsAdaptation=pending, reviewConnections=[s for s in row['adapt'] if s not in row['example']['sets']], editorPending=row['kernelBinding'] == 'pending-editor', kernelBinding=row['kernelBinding'], warnings=warnings, limits=row['limits'], runtimeVerified=False, nativeCalled=False, selected={'entry': entry_kind if entry or entry_kind == 'embedded' else None, 'enabled': enable if entry and entry_kind == 'guarded' else None, 'equivalent': equivalent})
    if equivalent:
        result.update(usedEquivalent=True, resultPort=[2, 0])
    return result
