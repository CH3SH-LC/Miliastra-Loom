from __future__ import annotations
from functools import lru_cache
import graph_ops as g
NEW_COMBAT = frozenset({857, 858, 859, 860, 861, 3800})
NEW_WORLD = frozenset({863, 864} | set(range(4547, 4562)) - {4552})


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def create_new(data, op):
    _require(op.get('typedNew') == '7.3' and op.get('graphKind') == 20000 and (g._mode(data) == 'beyond'), 'typedNew requires a 7.3 Beyond server graph')
    nodes = op.get('nodes')
    _require(isinstance(nodes, list) and nodes and all((isinstance(n, dict) for n in nodes)), 'expected a node list')
    ids = {g._integer(n.get('def'), 'definition', 1) for n in nodes}
    combat, world = (ids & NEW_COMBAT, ids & NEW_WORLD)
    _require(bool(combat) != bool(world), 'expected one supported 7.3 extension family')
    module = g._special_module('combat_installed' if combat else 'world_nodes')
    return module.create(data, op)
PRE_AIM = frozenset({200276, 200277, 200278, 200280, 200281, 200282})
PRE_AIM_OPTIONS = {6810: '默认', 6811: '当前', 6812: '上一次成功'}
BOXES = {200051: 5, 200059: 6, 200111: 5, 200112: 5, 200113: 5, 200114: 6, 200115: 6, 200116: 6}
TYPE_SOURCES = {(20001, 200050), (20002, 200050), (20007, 200312)}
RAY_TYPES = {(20001, 200110), (20002, 200110), (20007, 200302)}
RAY_CASTS = {(20001, 200109), (20002, 200109), (20007, 200301)}


def _element_groups():
    groups = {}
    for k, d in TYPE_SOURCES:
        groups[k, d, 4, 0] = 200015
    for k, d in RAY_TYPES:
        groups[k, d, 4, 0] = 200053 if k == 20007 else 200042
    for k, d in RAY_CASTS:
        groups[k, d, 3, 5] = 200015
        groups[k, d, 3, 6] = 200042
    for d, i in BOXES.items():
        groups[20002, d, 3, i] = 200015
    return groups


def _compatible_elements(output_group, input_group):
    return output_group == input_group or (output_group, input_group) == (200053, 200042)


def _updates():
    yield ((20000, 304, 4, 8), ('受击等级', 6, 210038, 14, 8))
    yield ((20000, 381, 4, 8), ('造物重量', 4, 5, 5, 8))
    yield ((20000, 697, 3, 6), ('发起者实体', 0, 1, 1, 6))
    for kind in (20001, 20002):
        for d in sorted(PRE_AIM):
            yield ((kind, d, 3, 1), ('获取类型', 6, 210054, 13, 1))
    yield ((20002, 200038, 3, 0), ('特效资产配置ID', 1, 0, 18, 4))
    yield ((20002, 200038, 3, 4), ('特效资产', 2, 3, 3, 0))
    for kind, d in sorted(TYPE_SOURCES):
        yield ((kind, d, 4, 0), (None, 10002, 17, 17, 0))
    for d, i in BOXES.items():
        yield ((20002, d, 3, i), (None, 10002, 17, 17, 5))


@lru_cache(maxsize=1)
def _schema():
    from types import SimpleNamespace
    base = g._compiler()._node_ledger()
    ledger = dict(base, ports=dict(base['ports']), kindPorts=dict(base['kindPorts']))
    specs = dict(g._base_specs())
    enums, kernels = map(dict, g._catalog_metadata())
    changes = {}
    for (k, d, side, i), (name, storage, generic, tag, kernel) in _updates():
        key = f'{d}:{k}'
        spec = dict(specs[key])
        old = ledger['kindPorts'].get((k, d, side, i))
        if d == 200038:
            old = base['kindPorts'][k, d, side, kernel]
            _require(old['name'] == name and old['serverParamType'] == tag, 'unexpected base effects layout')
        elif name is None:
            _require(old is not None and (old['storageKind'], old['serverParamType']) == (0, 17), 'unexpected base entity filter')
            name = old['name']
        else:
            _require(old is None, 'base ledger already contains a new port')
        label = {0: '实体引用', 1: 'uint', 2: 'int', 4: 'float', 6: 'enum', 10002: '列表'}[storage]
        p = dict(old or {}, kind=side, index=i, name=name, direction='in' if side == 3 else 'out', typeCode=storage, typeName=label, storageKind=storage, storageName=label, genericId=generic, serverParamType=tag, isValueSlot=storage in (1, 2, 4, 6), writable=side == 3 and storage in (1, 2, 4, 6), evidence=f'7.3 {key} {side}:{i}')
        ledger['kindPorts'][k, d, side, i] = p
        if k == 20000:
            ledger['ports'][d, side, i] = p
        role = 'valueInputs' if side == 3 else 'valueOutputs'
        pins = spec[role].copy()
        summary = {'kind': side, 'index': i, 'name': name, 'type': label, 'isValueSlot': p['isValueSlot'], 'required': None, 'default': None}
        if old is None:
            _require(i == len(pins), 'non-contiguous port')
            pins.append(summary)
            spec['portCount'] += 1
        else:
            _require(pins[i]['index'] == i, 'non-canonical port')
            pins[i] = summary
        spec[role] = pins
        specs[key] = spec
        kernels[d, k, side, i] = (side, kernel)
        if d in PRE_AIM:
            enums[d, k, side, i] = {'enumGroupId': 200054, 'enumName': '预瞄准结果数据获取类型', 'declaredValue': 6810, 'options': [{'name': label, 'value': value} for value, label in PRE_AIM_OPTIONS.items()]}
        if d == 304:
            enums[d, k, side, i] = next((v for v in enums.values() if v.get('enumGroupId') == 200038))
        changes.setdefault((k, d), []).append({'side': side, 'index': i, 'kernel': kernel, 'name': name, 'storage': storage, 'tag': tag, 'added': old is None})
    for key, group in _element_groups().items():
        port = ledger['kindPorts'][key]
        _require((port['storageKind'], port['serverParamType']) == (10002, 17), 'bad filter-list binding')
        ledger['kindPorts'][key] = dict(port, elementEnum=group)
    ray = [enums[d, kind, 3, 1] for kind, d in [(20007, 200302), (20002, 200110)]]
    subset, full = [{(v['name'], v['value']) for v in e['options']} for e in ray]
    _require([e['enumGroupId'] for e in ray] == [200053, 200042] and subset < full and ({v for name, v in subset} == {2601, 2602, 2605}), 'client ray enum mismatch')
    return SimpleNamespace(ledger=ledger, specs=specs, enums=enums, kernels=kernels, changes=changes, compatible_elements=_compatible_elements)


def _verify(record, schema):
    reviewed = []
    groups = _element_groups()
    by_index = {n.index: n.definition_id for n in record.nodes}
    for n in record.nodes:
        k, d = (record.header[2], n.definition_id)
        for edge in g.edges.parse_connections(n):
            expected = groups.get((k, d, edge.target_kind, edge.target_index))
            if edge.target_kind == 3 and edge.target_node == n.index and expected:
                source = by_index.get(edge.source_node)
                _require(_compatible_elements(groups.get((k, source, edge.source_kind, edge.source_index)), expected), 'incompatible list element enum on readback')
        changes = schema.changes.get((k, d), [])
        if not changes:
            continue
        for update in changes:
            if update['side'] != 3:
                continue
            i = update['index']
            pin = g._one([f for f in n.fields if f.number == 4 and g._pin_key(f) == (3, i)], '7.3 input')
            fields = pin.children()
            _require(g.edges._signature(g.dv.msg(fields, 2)) == (3, update['kernel']), 'input has a legacy or invalid kernel signature')
            _require(g.dv.num(fields, 4, 0) == update['tag'], '7.3 input tag mismatch')
            if d in PRE_AIM or d == 200038:
                value = g._read_constant(n, k, i)
                if d in PRE_AIM:
                    _require(value in PRE_AIM_OPTIONS, 'unproved pre-aim option')
            elif d in BOXES or d == 697:
                _require(any((f.number == 5 for f in fields)), '7.3 input requires a data edge')
        reviewed.append({'nodeId': n.index, 'definitionId': d, 'ports': changes})
    return reviewed


def verify(data, graph_id):
    token = g._schema.set(_schema())
    try:
        return _verify(g._record(data, graph_id), _schema())
    finally:
        g._schema.reset(token)


def apply(data, op):
    _require(op.get('schema') == '7.3' and op.get('op') in ('graph.create', 'graph.set_input') and (g._mode(data) == 'beyond'), 'schema must be 7.3 on a Beyond graph operation')
    original = {key: value for key, value in op.items() if key != 'schema'}
    if op['op'] == 'graph.set_input':
        verify(data, op['graphId'])
    token = g._schema.set(_schema())
    try:
        result, report = g.apply(data, original)
        changes = _verify(g._record(result, op['graphId']), _schema())
        return (result, dict(report, schema='7.3', updatedPorts=changes))
    finally:
        g._schema.reset(token)
