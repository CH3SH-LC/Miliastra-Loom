from __future__ import annotations
from contracts import load, pairs
import hashlib
import json
import struct
from pathlib import Path
import gil_container as gc
NODEGRAPH_LEDGER = Path(__file__).with_name('pins.json')
KIND_MIRROR = 'types.json'
KIND_MIRROR_OPTIONAL_FIELD3 = frozenset({(20001, 200005)})
GRAPH_KINDS = (20000, 20001, 20002, 20005, 20007)
GRAPH_KIND_FROM_ZERO = (20001, 20002, 20007)
GRAPH_KIND_NODE_REFUSAL = ('graphKind {kind}: a node-plan for this graph kind is refused. The record body of the {kind} samples '
 'carries field 100 (and field 101 for 20001) and the nodes carry field 8 (20002) / field 11 (20007); '
 'those fields are measured but not decoded (GRAPH-KIND.md §3, F20), so writing 20000-shaped nodes for '
 '{kind} would silently drop them. The node field 3 mirror is now resolvable from the kind-mirror data '
 'source (F30), but a node still needs the fields above. Use the clone path (omit nodes/edges/values) to '
 'copy the real sample record, the from-zero path (empty nodes/edges/values) for a zero-node graph of '
 '20001/20002/20007, or graphKind 20000 for a node-plan.')
GRAPH_KIND_NODE_PLAN = (20001, 20002, 20007)
KIND_SLOT_SUB_FIELD = 101
_LEGACY_CLIENT_SLOT = 85
GRAPH_KIND_BODY_FIELDS = {20001: ((100, gc.WIRE_VARINT, 1), (101, gc.WIRE_32BIT, 1050253722)), 20002: ((100, gc.WIRE_VARINT, 1),), 20007: ((100, gc.WIRE_VARINT, 1),)}
GRAPH_KIND_NODE_EXTRA_FIELD = {(20002, 200042): (8, 6), (20007, 200126): (11, 1)}


class CompileError(ValueError):
    pass


def _require(mapping: dict, key: str, where: str):
    if not isinstance(mapping, dict) or key not in mapping:
        raise CompileError(f'{where}: missing required key {key!r}')
    return mapping[key]


def _as_int(value, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CompileError(f'{where}: expected an integer, got {value!r}')
    return value


def _as_str(value, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise CompileError(f'{where}: expected a non-empty string, got {value!r}')
    return value


def _as_number(value, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CompileError(f'{where}: expected a number, got {value!r}')
    return float(value)


def _as_items(value, where: str) -> list:
    if not isinstance(value, list):
        raise CompileError(f'{where}: expected a list, got {type(value).__name__}')
    return value


def _parse_graph_id(item, where):
    return _as_int(_require(item, 'graphId', where), f'{where}.graphId')


def _parse_clone_from(item: dict, where: str) -> dict | None:
    raw = item.get('cloneFrom')
    if raw is None:
        return None
    clone_where = f'{where}.cloneFrom'
    if not isinstance(raw, dict):
        raise CompileError(f'{clone_where}: expected an object, got {type(raw).__name__}')
    source_gil = _as_str(_require(raw, 'sourceGil', clone_where), f'{clone_where}.sourceGil')
    level_id = raw.get('levelId')
    if level_id is not None:
        level_id = _as_int(level_id, f'{clone_where}.levelId')
        if level_id < 1:
            raise CompileError(f'{clone_where}.levelId: must be positive, got {level_id}')
    source_graph_id = raw.get('sourceGraphId')
    if source_graph_id is not None:
        source_graph_id = _as_int(source_graph_id, f'{clone_where}.sourceGraphId')
        if source_graph_id < 1:
            raise CompileError(f'{clone_where}.sourceGraphId: must be positive, got {source_graph_id}')
    if level_id is None and source_graph_id is None:
        raise CompileError(f"{clone_where}: needs 'sourceGraphId', or 'levelId' to select the source file's first graph; both are absent, so no graph is named")
    return {'sourceGil': source_gil, 'levelId': level_id, 'sourceGraphId': source_graph_id}


def _parse_graph_nodes(value, where: str) -> list[dict]:
    nodes = []
    for i, item in enumerate(_as_items(value, where)):
        item_where = f'{where}[{i}]'
        if not isinstance(item, dict):
            raise CompileError(f'{item_where}: expected an object, got {type(item).__name__}')
        definition_id = _as_int(_require(item, 'definitionId', item_where), f'{item_where}.definitionId')
        if definition_id < 1:
            raise CompileError(f'{item_where}.definitionId: must be positive, got {definition_id}')
        node = {'definitionId': definition_id, 'x': _as_number(_require(item, 'x', item_where), f'{item_where}.x'), 'y': _as_number(_require(item, 'y', item_where), f'{item_where}.y'), 'genericDeclarations': _parse_generic_declarations(item.get('genericDeclarations', []), f'{item_where}.genericDeclarations')}
        nodes.append(node)
    return nodes


def _parse_generic_declarations(value, where: str) -> list[dict]:
    declarations = []
    seen: set[tuple[int, int]] = set()
    for i, item in enumerate(_as_items(value, where)):
        item_where = f'{where}[{i}]'
        if not isinstance(item, dict):
            raise CompileError(f'{item_where}: expected an object, got {type(item).__name__}')
        kind = _as_int(_require(item, 'kind', item_where), f'{item_where}.kind')
        if kind not in (1, 2, 3, 4):
            raise CompileError(f'{item_where}.kind: pin kind must be 1..4, got {kind}')
        index = _as_int(_require(item, 'index', item_where), f'{item_where}.index')
        if index < 0:
            raise CompileError(f'{item_where}.index: must be non-negative, got {index}')
        storage = _as_int(_require(item, 'storage', item_where), f'{item_where}.storage')
        if storage < 0:
            raise CompileError(f'{item_where}.storage: must be non-negative, got {storage}')
        server_type = _as_int(_require(item, 'serverParamType', item_where), f'{item_where}.serverParamType')
        if server_type < 0:
            raise CompileError(f'{item_where}.serverParamType: must be non-negative, got {server_type}')
        if (kind, index) in seen:
            raise CompileError(f'{item_where}: pin {kind}:{index} is declared twice')
        seen.add((kind, index))
        declarations.append({'kind': kind, 'index': index, 'storage': storage, 'serverParamType': server_type})
    return declarations


def _parse_graph_edges(value, where: str, node_count: int) -> list[dict]:
    edges = []
    seen: set[tuple] = set()
    for i, item in enumerate(_as_items(value, where)):
        item_where = f'{where}[{i}]'
        if not isinstance(item, dict):
            raise CompileError(f'{item_where}: expected an object, got {type(item).__name__}')
        edge = {}
        for key in ('from', 'to'):
            node = _as_int(_require(item, key, item_where), f'{item_where}.{key}')
            if not 0 <= node < node_count:
                raise CompileError(f'{item_where}.{key}: node index {node} is outside 0..{node_count - 1}')
            edge[key] = node
        for key in ('fromKind', 'toKind'):
            kind = _as_int(_require(item, key, item_where), f'{item_where}.{key}')
            if kind not in (1, 2, 3, 4):
                raise CompileError(f'{item_where}.{key}: pin kind must be 1..4, got {kind}')
            edge[key] = kind
        for key in ('fromIndex', 'toIndex'):
            index = _as_int(_require(item, key, item_where), f'{item_where}.{key}')
            if index < 0:
                raise CompileError(f'{item_where}.{key}: must be non-negative, got {index}')
            edge[key] = index
        if (edge['fromKind'], edge['toKind']) not in ((2, 1), (4, 3)):
            raise CompileError(f"{item_where}: illegal edge pairing {edge['fromKind']}->{edge['toKind']}; only 2->1 (execution) and 4->3 (data) are written")
        if edge['from'] == edge['to']:
            raise CompileError(f"{item_where}: self edge {edge['from']}->{edge['to']} is not written")
        key = (edge['from'], edge['fromKind'], edge['fromIndex'], edge['to'], edge['toKind'], edge['toIndex'])
        if key in seen:
            raise CompileError(f'{item_where}: duplicate edge {key}')
        seen.add(key)
        edges.append(edge)
    return edges
GRAPH_VALUE_SLOTS: dict[str, tuple[int, object, str]] = {'int': (3, int, 'int'), 'bool': (4, bool, 'bool'), 'float': (5, (int, float), 'float'), 'string': (6, str, 'string'), 'config-id': (20, int, 'config-id'), 'enum': (14, int, 'enum')}
GRAPH_ENUM_SERVER_TYPES = (13, 14, 18)


def _parse_graph_value(item: dict, where: str) -> dict:
    slot = _as_str(_require(item, 'slot', where), f'{where}.slot')
    if slot not in GRAPH_VALUE_SLOTS:
        raise CompileError(f'{where}.slot: expected one of {sorted(GRAPH_VALUE_SLOTS)}, got {slot!r}')
    expected, _typ, key = GRAPH_VALUE_SLOTS[slot]
    server_type = _as_int(_require(item, 'serverParamType', where), f'{where}.serverParamType')
    parsed = {'slot': slot, 'serverParamType': server_type}
    if slot == 'enum':
        if server_type not in GRAPH_ENUM_SERVER_TYPES:
            raise CompileError(f"{where}.serverParamType: {server_type} is not an enum type; slot 'enum' needs one of {list(GRAPH_ENUM_SERVER_TYPES)} (4 is bool)")
        if 'genericId' in item:
            generic_id = _as_int(item['genericId'], f'{where}.genericId')
            if generic_id < 0:
                raise CompileError(f'{where}.genericId: must be non-negative, got {generic_id}')
            parsed['genericId'] = generic_id
    else:
        if server_type != expected:
            raise CompileError(f'{where}.serverParamType: {server_type} contradicts slot {slot!r} (expected {expected})')
        if 'genericId' in item:
            raise CompileError(f"{where}.genericId: only accepted for slot 'enum'")
    holder = _require(item, 'value', where)
    if not isinstance(holder, dict) or key not in holder:
        raise CompileError(f'{where}.value: expected an object with key {key!r}')
    raw = holder[key]
    if slot == 'bool':
        if not isinstance(raw, bool):
            raise CompileError(f'{where}.value.bool: expected true/false, got {raw!r}')
    elif slot == 'string':
        if not isinstance(raw, str):
            raise CompileError(f'{where}.value.string: expected a string, got {raw!r}')
    elif slot == 'float':
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise CompileError(f'{where}.value.float: expected a number, got {raw!r}')
    else:
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise CompileError(f'{where}.value.{key}: expected an integer, got {raw!r}')
        if slot in ('config-id', 'enum') and raw < 0:
            raise CompileError(f'{where}.value.{key}: must be non-negative, got {raw}')
    parsed['value'] = raw
    return parsed


def _parse_graph_values(value, where: str, node_count: int) -> list[dict]:
    values = []
    seen: set[tuple[int, int]] = set()
    for i, item in enumerate(_as_items(value, where)):
        item_where = f'{where}[{i}]'
        if not isinstance(item, dict):
            raise CompileError(f'{item_where}: expected an object, got {type(item).__name__}')
        node = _as_int(_require(item, 'node', item_where), f'{item_where}.node')
        if not 0 <= node < node_count:
            raise CompileError(f'{item_where}.node: node index {node} is outside 0..{node_count - 1}')
        port_index = _as_int(_require(item, 'portIndex', item_where), f'{item_where}.portIndex')
        if port_index < 0:
            raise CompileError(f'{item_where}.portIndex: must be non-negative, got {port_index}')
        if (node, port_index) in seen:
            raise CompileError(f'{item_where}: node {node} data input {port_index} carries two values')
        seen.add((node, port_index))
        parsed = _parse_graph_value(item, item_where)
        parsed['node'] = node
        parsed['portIndex'] = port_index
        values.append(parsed)
    return values


def _parse_nodegraph(value) -> list[dict]:
    items = []
    for i, item in enumerate(_as_items(value, 'nodegraph')):
        where = f'nodegraph[{i}]'
        if not isinstance(item, dict):
            raise CompileError(f'{where}: expected an object, got {type(item).__name__}')
        graph_id = _parse_graph_id(item, where)
        name = _as_str(_require(item, 'name', where), f'{where}.name')
        plan_keys = [key for key in ('nodes', 'edges', 'values') if key in item]
        clone_from = _parse_clone_from(item, where)
        if clone_from is not None:
            if plan_keys:
                raise CompileError(f"{where}: a clone entry copies a source record and takes no 'nodes'/'edges'/'values'; got {plan_keys}")
            if 'graphKind' in item:
                raise CompileError(f'{where}.graphKind: a clone entry reads the graph kind from the source record; remove graphKind or use a graph-plan')
            items.append({'graphId': graph_id, 'name': name, 'nodes': None, 'graphKind': None, 'cloneFrom': clone_from})
            continue
        graph_kind = _as_int(item.get('graphKind', 20000), f'{where}.graphKind')
        if graph_kind not in GRAPH_KINDS:
            raise CompileError(f'{where}.graphKind: {graph_kind} is not one of {list(GRAPH_KINDS)}')
        if not plan_keys:
            items.append({'graphId': graph_id, 'name': name, 'graphKind': graph_kind, 'nodes': None})
            continue
        if len(plan_keys) != 3:
            raise CompileError(f"{where}: a graph-plan needs 'nodes', 'edges' and 'values' together; got only {plan_keys}")
        nodes = _parse_graph_nodes(item['nodes'], f'{where}.nodes')
        if not nodes:
            if graph_kind == 20000:
                raise CompileError(f'{where}.nodes: a graph-plan needs at least one node; omit nodes/edges/values entirely to write the legacy zero-node record')
            if graph_kind not in GRAPH_KIND_FROM_ZERO:
                raise CompileError(f'{where}: graphKind {graph_kind} has no from-zero encoding. Only 20001/20002/20007 are encoded from the sample record header; omit nodes/edges/values to clone the real 20005 sample empty graph instead.')
        edges = _parse_graph_edges(item['edges'], f'{where}.edges', len(nodes))
        values = _parse_graph_values(item['values'], f'{where}.values', len(nodes))
        if nodes and graph_kind != 20000 and (graph_kind not in GRAPH_KIND_NODE_PLAN):
            raise CompileError(f'{where}: ' + GRAPH_KIND_NODE_REFUSAL.format(kind=graph_kind))
        value_pins = {(entry['node'], entry['portIndex']) for entry in values}
        for j, edge in enumerate(edges):
            if edge['toKind'] == 3 and (edge['to'], edge['toIndex']) in value_pins:
                raise CompileError(f"{where}.edges[{j}]: data input node {edge['to']} port {edge['toIndex']} already carries a value; a value pin is never also connected")
        items.append({'graphId': graph_id, 'name': name, 'graphKind': graph_kind, 'nodes': nodes, 'edges': edges, 'values': values})
    return items
NODEGRAPH_FIELD = 10
GRAPH_ENTRY_FIELD = 1
GRAPH_RECORD_FIELD = 1
GRAPH_HEADER_FIELD = 1
GRAPH_NAME_FIELD = 2
GRAPH_NODE_FIELD = 3
GNODE_INDEX_FIELD = 1
GNODE_KIND_FIELD = 2
GNODE_KIND_MIRROR_FIELD = 3
GNODE_PIN_FIELD = 4
GNODE_X_FIELD = 5
GNODE_Y_FIELD = 6
GPIN_DECL_FIELD = 3
GPARAM_STORAGE_FIELD = 1
GPARAM_VERSION_FIELD = 2
GPARAM_SLOT_FIELD = 4
GPARAM_SLOT_TYPE_FIELD = 100
GRAPH_VALUE_STORAGE = {3: (2, 102), 4: (6, 106), 5: (4, 104), 6: (5, 105), 13: (6, 106), 14: (6, 106), 18: (6, 106), 20: (1, 101)}
GRAPH_DECL_VALUE_FIELD = {1: 101, 2: 102, 4: 104, 5: 105, 6: 106, 10002: 109, 10003: 112}
GRAPH_DECL_NO_VALUE = frozenset((0,))
_LEDGER_CACHE: dict = {}


def _node_ledger() -> dict:
    if 'ledger' in _LEDGER_CACHE:
        return _LEDGER_CACHE['ledger']
    try:
        document = json.loads(NODEGRAPH_LEDGER.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise CompileError(f'nodegraph: cannot read the port ledger {NODEGRAPH_LEDGER}: {exc}') from exc
    ports: dict[tuple[int, int, int], dict] = {}
    choices: dict[tuple[int, str], list[dict]] = {}
    definitions: set[int] = set()
    kind_ports: dict[tuple[int, int, int, int], dict] = {}
    kind_choices: dict[tuple[int, int, str], list[dict]] = {}
    kind_definitions: dict[int, set[int]] = {}
    for variant in document.get('variants') or []:
        definition_id = variant.get('definitionId')
        graph_kind = variant.get('graphKind')
        if not isinstance(definition_id, int) or graph_kind not in GRAPH_KINDS:
            continue
        kind_definitions.setdefault(graph_kind, set()).add(definition_id)
        for port in variant.get('ports') or []:
            kind_ports.setdefault((graph_kind, definition_id, port.get('kind'), port.get('index')), port)
        for group in variant.get('genericChoices') or []:
            kind_choices.setdefault((graph_kind, definition_id, group.get('port')), group.get('choices') or [])
        if graph_kind != 20000:
            continue
        definitions.add(definition_id)
        for port in variant.get('ports') or []:
            ports.setdefault((definition_id, port.get('kind'), port.get('index')), port)
        for group in variant.get('genericChoices') or []:
            choices.setdefault((definition_id, group.get('port')), group.get('choices') or [])
    ledger = {'ports': ports, 'choices': choices, 'definitions': definitions, 'kindPorts': kind_ports, 'kindChoices': kind_choices, 'kindDefinitions': kind_definitions}
    _LEDGER_CACHE['ledger'] = ledger
    return ledger


def _ledger_port(ledger: dict, definition_id: int, kind: int, index: int) -> dict:
    port = ledger['ports'].get((definition_id, kind, index))
    if port is None:
        raise CompileError(f'nodegraph: definition {definition_id} has no ledger port {kind}:{index}')
    return port


def _is_generic_port(port: dict) -> bool:
    return port.get('serverParamType') in (0, None) or port.get('storageKind') == 10000


def _node_catalog():
    return _LEDGER_CACHE['catalog']


def _is_subsequence(needle: list[int], haystack: list[int]) -> bool:
    iterator = iter(haystack)
    return all((value in iterator for value in needle))


def _predict_mirror(table: dict, definition_id: int, choices: list[int]) -> tuple[int | None, str]:
    variants = table.get((20000, definition_id))
    if not variants:
        return (definition_id, 'no-catalog-variants')
    zero = [variant for variant_choices, variant in variants if variant_choices and (not any(variant_choices))]
    if not choices:
        if definition_id in zero:
            return (definition_id, 'no-declaration->base')
        if len(zero) == 1:
            return (zero[0], 'no-declaration->zero-variant')
        return (None, f'no-declaration-zero-candidates:{len(zero)}')
    if all((value == 0 for value in choices)) and definition_id in zero:
        return (definition_id, 'all-zero-choices->base')
    exact = [variant for variant_choices, variant in variants if variant_choices == tuple(choices)]
    if len(exact) == 1:
        return (exact[0], 'exact')
    if len(exact) > 1:
        return (None, f'multi-exact:{choices}')
    prefix = [variant for variant_choices, variant in variants if variant_choices[:len(choices)] == tuple(choices)]
    if len(prefix) == 1:
        return (prefix[0], 'prefix')
    if len(prefix) > 1:
        return (None, f'multi-prefix:{choices}')
    subsequence = [variant for variant_choices, variant in variants if _is_subsequence(choices, list(variant_choices))]
    if len(subsequence) == 1:
        return (subsequence[0], 'subsequence')
    if not subsequence:
        return (None, f'no-match:{choices}')
    return (None, f'multi-subsequence:{choices}')


def _kind_mirror():
    import hashlib
    return {'sha256': hashlib.sha256(Path(__file__).with_name('types.json').read_bytes()).hexdigest(), 'byKey': {(r['graphKind'], r['definitionId']): r for r in load('types')}}


def _kind_mirror_pins(bindings: dict) -> list[tuple[int, int]]:
    pins = []
    for key in bindings:
        try:
            kind_text, index_text = key.split(':', 1)
            pins.append((int(kind_text), int(index_text)))
        except (AttributeError, ValueError) as exc:
            raise CompileError(f"nodegraph: kind-mirror variant binding key {key!r} is not '<pin kind>:<pin index>'") from exc
    return sorted(pins)


def _kind_mirror_values(row: dict, choices: list[int]) -> tuple[list | None, str]:
    variants = row.get('variants') or []
    ordered: list[tuple[tuple[int, ...], object]] = []
    pins: list[tuple[int, int]] | None = None
    for variant in variants:
        if not isinstance(variant, dict):
            raise CompileError('nodegraph: kind-mirror variant group holds a non-object entry')
        bindings = variant.get('bindings') or {}
        if not isinstance(bindings, dict):
            raise CompileError('nodegraph: kind-mirror variant group has no bindings object')
        variant_pins = _kind_mirror_pins(bindings)
        if pins is None:
            pins = variant_pins
        elif variant_pins != pins:
            raise CompileError('nodegraph: kind-mirror variant groups bind different generic pins; the choice tuple has no single meaning')
        ordered.append((tuple((bindings[f'{kind}:{index}'] for kind, index in pins)), variant.get('kind')))
    if not ordered:
        return (None, 'no-variants')
    needle = tuple(choices)
    exact = [kind for sequence, kind in ordered if sequence == needle]
    if len(exact) == 1:
        return (exact[0], 'exact')
    if len(exact) > 1:
        return (None, f'multi-exact:{choices}')
    prefix = [kind for sequence, kind in ordered if sequence[:len(needle)] == needle]
    if len(prefix) == 1:
        return (prefix[0], 'prefix')
    if len(prefix) > 1:
        return (None, f'multi-prefix:{choices}')
    subsequence = [kind for sequence, kind in ordered if _is_subsequence(choices, list(sequence))]
    if len(subsequence) == 1:
        return (subsequence[0], 'subsequence')
    if not subsequence:
        return (None, f'no-match:{choices}')
    return (None, f'multi-subsequence:{choices}')


def _kind_mirror_tuple(kind, graph_kind: int) -> list:
    if not isinstance(kind, list) or len(kind) != 4:
        raise CompileError(f'nodegraph: kind-mirror data source declares {kind!r} for graphKind {graph_kind}; need a four-element kind tuple')
    if kind[0] != 10001 or kind[1] != graph_kind or kind[2] != 22000:
        raise CompileError(f'nodegraph: kind-mirror data source declares {kind!r} for graphKind {graph_kind}; need 10001 / {graph_kind} / 22000 in the first three positions')
    if kind[3] is not None and (not isinstance(kind[3], int)):
        raise CompileError(f'nodegraph: kind-mirror data source declares a non-integer second kind id in {kind!r}')
    return list(kind)


def _kind_mirror_declaration(graph_kind: int, definition_id: int, choices: list[int] | tuple=()) -> dict:
    data = _kind_mirror()
    key = (graph_kind, definition_id)
    row = data['byKey'].get(key)
    if row is None:
        raise CompileError(f'nodegraph: graphKind {graph_kind} definition {definition_id} has no row in the kind-mirror data source {KIND_MIRROR}; no second-kind declaration exists for it')
    if key in KIND_MIRROR_OPTIONAL_FIELD3:
        raise CompileError(f'nodegraph: graphKind {graph_kind} definition {definition_id} is the measured optional-field-3 shape: every observed graph node of this definition carries no node field 3 while its asset declares variant kind 10, so a new node has no measured value to write (MIRROR-RULE.md §6.2)')
    resolution = row.get('resolution')
    choice_list = [int(choice) for choice in choices]
    if resolution == 'static':
        kind, rule = (row.get('mirrorKind'), 'static')
    elif resolution == 'variant-constant':
        kind, rule = (row.get('variantKind'), 'variant-constant')
    elif resolution == 'variant-choice':
        kind, match = _kind_mirror_values(row, choice_list)
        if kind is None:
            raise CompileError(f"nodegraph: graphKind {graph_kind} definition {definition_id} declares {len(row.get('variants') or [])} generic variants that need the node's generic pin choices; with choices {choice_list} the variant match is {match}. No non-20000 graph sample instantiates this definition, so the mirror is refused rather than guessed (MIRROR-RULE.md §6.4)")
        rule = f'variant-choice:{match}'
    elif resolution == 'none':
        raise CompileError(f'nodegraph: graphKind {graph_kind} definition {definition_id} declares neither a static second kind (node asset field 4 > 2) nor a generic variant group (field 4 > 3); the only remaining rule would be to copy node field 2, which the measured samples disprove (MIRROR-RULE.md §7 #2), so the mirror is refused')
    else:
        raise CompileError(f'nodegraph: graphKind {graph_kind} definition {definition_id} has unknown resolution {resolution!r} in {KIND_MIRROR}')
    kind = _kind_mirror_tuple(kind, graph_kind)
    return {'graphKind': graph_kind, 'definitionId': definition_id, 'resolution': resolution, 'rule': rule, 'kind': kind, 'mirrorDefinitionId': kind[3], 'choices': choice_list, 'dataSource': str(KIND_MIRROR), 'dataSourceSha256': data['sha256']}


def _choice_enum_value(choice: dict) -> int | None:

    def walk(items):
        for item in items or []:
            if not isinstance(item, dict):
                continue
            if item.get('f') == 106:
                for child in item.get('m') or []:
                    if child.get('f') == 1 and isinstance(child.get('v'), int):
                        return child['v']
            found = walk(item.get('m'))
            if found is not None:
                return found
        return None
    return walk(choice.get('declaredDefault'))


def _graph_enum_choice(ledger: dict, definition_id: int, kind: int, index: int, enum_value: int, generic_id: int | None) -> dict:
    choices = ledger['choices'].get((definition_id, f'{kind}:{index}')) or []
    matches = [choice for choice in choices if choice.get('storageKind') == 6 and choice.get('serverParamType') in GRAPH_ENUM_SERVER_TYPES]
    if generic_id is not None:
        matches = [choice for choice in matches if choice.get('genericId') == generic_id]
    by_value = [choice for choice in matches if _choice_enum_value(choice) == enum_value]
    if len(by_value) == 1:
        return by_value[0]
    if not by_value and len(matches) == 1:
        return matches[0]
    generic_note = f' (genericId {generic_id})' if generic_id is not None else ''
    if len(by_value) > 1:
        raise CompileError(f'nodegraph: definition {definition_id} pin {kind}:{index} has {len(by_value)} enum generic choices{generic_note} declaring literal {enum_value}; need exactly 1')
    raise CompileError(f'nodegraph: definition {definition_id} pin {kind}:{index} has {len(matches)} enum generic choices{generic_note} and none declares literal {enum_value}; a generic enum constant must name a literal the ledger declares')


def _graph_declaration_choice(ledger: dict, definition_id: int, kind: int, index: int, storage: int, server_type: int) -> dict:
    port = _ledger_port(ledger, definition_id, kind, index)
    if not _is_generic_port(port):
        raise CompileError(f'nodegraph: genericDeclarations names definition {definition_id} pin {kind}:{index}, but that ledger port is not generic')
    choices = ledger['choices'].get((definition_id, f'{kind}:{index}')) or []
    matches = [choice for choice in choices if choice.get('serverParamType') == server_type and choice.get('storageKind') == storage]
    if len(matches) != 1:
        by_type = [choice for choice in choices if choice.get('serverParamType') == server_type]
        raise CompileError(f'nodegraph: definition {definition_id} pin {kind}:{index} has {len(matches)} generic choices for (storage {storage}, serverParamType {server_type}) and {len(by_type)} for that serverParamType; need exactly 1')
    return matches[0]


def _graph_plan_choices(item: dict, ledger: dict) -> dict:
    nodes = item['nodes']
    upstream: dict[tuple[int, int, int], dict] = {}
    for ordinal, node in enumerate(nodes):
        for declaration in node.get('genericDeclarations') or []:
            choice = _graph_declaration_choice(ledger, node['definitionId'], declaration['kind'], declaration['index'], declaration['storage'], declaration['serverParamType'])
            upstream[ordinal + 1, declaration['kind'], declaration['index']] = choice
    edge_declarations: dict[tuple[int, int, int], dict] = {}
    for edge in item['edges']:
        if edge['fromKind'] != 4:
            continue
        choice = _graph_generic_choice(ledger, nodes[edge['to']]['definitionId'], 3, edge['toIndex'], nodes[edge['from']]['definitionId'], 4, edge['fromIndex'], upstream=upstream, source_node=edge['from'] + 1)
        if choice is not None:
            edge_declarations[edge['to'] + 1, 3, edge['toIndex']] = choice
    value_choices: dict[tuple[int, int, int], dict] = {}
    for entry in item['values']:
        definition_id = nodes[entry['node']]['definitionId']
        port = _ledger_port(ledger, definition_id, 3, entry['portIndex'])
        if not _is_generic_port(port):
            continue
        if entry['slot'] == 'enum':
            choice = _graph_enum_choice(ledger, definition_id, 3, entry['portIndex'], entry['value'], entry.get('genericId'))
        else:
            choice = _graph_declaration_choice(ledger, definition_id, 3, entry['portIndex'], GRAPH_VALUE_STORAGE[entry['serverParamType']][0], entry['serverParamType'])
        value_choices[entry['node'] + 1, 3, entry['portIndex']] = choice
    declarations = dict(upstream)
    declarations.update(edge_declarations)
    declarations.update(value_choices)
    return {'upstream': upstream, 'edgeDeclarations': edge_declarations, 'valueChoices': value_choices, 'declarations': declarations}


def _graph_node_mirrors(item: dict, ledger: dict) -> list[dict]:
    choices = _graph_plan_choices(item, ledger)
    declarations = choices['declarations']
    catalog = _node_catalog()
    mirrors = []
    for ordinal, node in enumerate(item['nodes']):
        definition_id = node['definitionId']
        pins = sorted(((kind, index) for pin_node, kind, index in declarations if pin_node == ordinal + 1))
        for (defn, kind, index), port in ledger['ports'].items():
            if defn != definition_id or kind != 3 or (not _is_generic_port(port)):
                continue
            if (ordinal + 1, kind, index) not in declarations:
                raise CompileError(f'nodegraph: node {ordinal} definition {definition_id} generic input {kind}:{index} has no concrete type (no connection, no value, no genericDeclarations), so the field 3 variant cannot be resolved; writing the base id would not match the editor')
        pin_choices = [declarations[ordinal + 1, kind, index]['choiceIndex'] for kind, index in pins]
        mirror, rule = _predict_mirror(catalog['table'], definition_id, pin_choices)
        if mirror is None:
            raise CompileError(f'nodegraph: node {ordinal} definition {definition_id} generic choices {pin_choices} do not resolve to exactly one catalog variant ({rule}); refusing to write the field 3 mirror')
        mirrors.append({'definitionId': definition_id, 'choiceIndexes': pin_choices, 'mirrorDefinitionId': mirror, 'rule': rule})
    return mirrors


def _graph_type_record(storage: int, server_type: int) -> bytes:
    fields = []
    if storage:
        fields.append(gc.Field(GPARAM_STORAGE_FIELD, gc.WIRE_VARINT, value=storage))
    slot = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=1), gc.Field(GPARAM_SLOT_TYPE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=server_type)]))])
    fields.append(gc.Field(GPARAM_SLOT_FIELD, gc.WIRE_LENGTH, data=slot))
    if storage not in GRAPH_DECL_NO_VALUE:
        value_field = GRAPH_DECL_VALUE_FIELD.get(storage)
        if value_field is None:
            raise CompileError(f'nodegraph: storage kind {storage} has no observed type-declaration value field')
        fields.append(gc.Field(value_field, gc.WIRE_LENGTH, data=b''))
    return gc.encode_fields(fields)


def _graph_type_declaration(choice: dict) -> gc.Field:
    storage = choice.get('storageKind')
    server_type = choice.get('serverParamType')
    if not isinstance(storage, int) or not isinstance(server_type, int):
        raise CompileError('nodegraph: ledger generic choice lacks storageKind/serverParamType')
    inner = []
    choice_index = choice.get('choiceIndex') or 0
    if choice_index:
        inner.append(gc.Field(1, gc.WIRE_VARINT, value=choice_index))
    inner.append(gc.Field(2, gc.WIRE_LENGTH, data=_graph_type_record(storage, server_type)))
    return gc.Field(GPIN_DECL_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=10000), gc.Field(2, gc.WIRE_VARINT, value=1), gc.Field(110, gc.WIRE_LENGTH, data=gc.encode_fields(inner))]))


def _graph_generic_choice(ledger: dict, target_def: int, target_kind: int, target_index: int, source_def: int, source_kind: int, source_index: int, upstream: dict | None=None, source_node: int | None=None) -> dict | None:
    target = _ledger_port(ledger, target_def, target_kind, target_index)
    if not _is_generic_port(target):
        return None
    source = _ledger_port(ledger, source_def, source_kind, source_index)
    choices = ledger['choices'].get((target_def, f'{target_kind}:{target_index}')) or []
    if _is_generic_port(source):
        key = (source_node, source_kind, source_index)
        declaration = (upstream or {}).get(key)
        if declaration is None:
            raise CompileError(f"nodegraph: data input definition {target_def} port {target_kind}:{target_index} is generic and the upstream definition {source_def} port {source_kind}:{source_index} is generic too and carries no f110 declaration; add a 'genericDeclarations' entry for that upstream pin (storage + serverParamType) so the concrete type is known")
        source_storage = declaration.get('storageKind')
        source_type = declaration.get('serverParamType')
        by_type = [choice for choice in choices if choice.get('serverParamType') == source_type]
        matches = [choice for choice in by_type if choice.get('storageKind') == source_storage]
        if len(matches) != 1:
            raise CompileError(f'nodegraph: upstream definition {source_def} pin {source_kind}:{source_index} declares (storage {source_storage}, serverParamType {source_type}) but definition {target_def} pin {target_kind}:{target_index} has {len(matches)} matching generic choices ({len(by_type)} for that serverParamType); need exactly 1')
        return matches[0]
    source_storage = source.get('storageKind')
    source_type = source.get('serverParamType')
    if source_storage is None or source_type is None:
        raise CompileError(f'nodegraph: upstream definition {source_def} port {source_kind}:{source_index} has no ledger storage/serverParamType')
    matches = [choice for choice in choices if choice.get('serverParamType') == source_type]
    if len(matches) != 1:
        raise CompileError(f'nodegraph: ledger has {len(matches)} generic choices for definition {target_def} port {target_kind}:{target_index} matching upstream serverParamType {source_type}; need exactly 1')
    return matches[0]


def _graph_kind_record(definition_id: int, graph_kind: int=20000) -> bytes:
    return gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=10001), gc.Field(2, gc.WIRE_VARINT, value=graph_kind), gc.Field(3, gc.WIRE_VARINT, value=22000), gc.Field(5, gc.WIRE_VARINT, value=definition_id)])


def _graph_pin_sig(kind: int, index: int) -> bytes:
    fields = [gc.Field(1, gc.WIRE_VARINT, value=kind)]
    if index:
        fields.append(gc.Field(2, gc.WIRE_VARINT, value=index))
    return gc.encode_fields(fields)


def _graph_connection(target_node: int, target_kind: int, target_index: int) -> bytes:
    signature = _graph_pin_sig(target_kind, target_index)
    return gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=target_node), gc.Field(2, gc.WIRE_LENGTH, data=signature), gc.Field(3, gc.WIRE_LENGTH, data=signature)])


def _graph_float32_bits(value: float) -> int:
    return int.from_bytes(struct.pack('<f', float(value)), 'little')


def _graph_value_payload(value_field: int, raw) -> bytes:
    if value_field == 104:
        return b'' if not raw else gc.encode_fields([gc.Field(1, gc.WIRE_32BIT, value=_graph_float32_bits(raw))])
    if value_field == 105:
        return b'' if not raw else gc.encode_fields([gc.Field(1, gc.WIRE_LENGTH, data=str(raw).encode('utf-8'))])
    return b'' if int(raw) == 0 else gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=int(raw))])


def _graph_param_record(entry: dict) -> bytes:
    server_type = entry['serverParamType']
    storage, value_field = GRAPH_VALUE_STORAGE[server_type]
    slot = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=1), gc.Field(GPARAM_SLOT_TYPE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=server_type)]))])
    fields = [gc.Field(GPARAM_STORAGE_FIELD, gc.WIRE_VARINT, value=storage), gc.Field(GPARAM_VERSION_FIELD, gc.WIRE_VARINT, value=1), gc.Field(GPARAM_SLOT_FIELD, gc.WIRE_LENGTH, data=slot)]
    fields.append(gc.Field(value_field, gc.WIRE_LENGTH, data=_graph_value_payload(value_field, entry['value'])))
    return gc.encode_fields(fields)


def _graph_form_a_record(choice: dict, server_type: int, value_field: int, raw, *, marker: bool=True, graph_kind: int=20000) -> bytes:
    storage = choice.get('storageKind')
    choice_index = choice.get('choiceIndex') or 0
    if not isinstance(storage, int) or isinstance(storage, bool):
        raise CompileError('nodegraph: a generic-pin value has no concrete storage; the ledger generic choice is missing storageKind')
    if not isinstance(server_type, int) or isinstance(server_type, bool):
        raise CompileError('nodegraph: a generic-pin value has no concrete serverParamType')
    if graph_kind in (20001, 20002):
        slot = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=2), gc.Field(101, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(2, gc.WIRE_VARINT, value=server_type)]))])
    elif graph_kind == 20000:
        slot = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=1), gc.Field(GPARAM_SLOT_TYPE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=server_type)]))])
    else:
        raise CompileError(f'nodegraph: no form-A slot layout for graphKind {graph_kind}')
    type_fields = []
    if storage:
        type_fields.append(gc.Field(GPARAM_STORAGE_FIELD, gc.WIRE_VARINT, value=storage))
    if marker:
        type_fields.append(gc.Field(GPARAM_VERSION_FIELD, gc.WIRE_VARINT, value=1))
    type_fields.append(gc.Field(GPARAM_SLOT_FIELD, gc.WIRE_LENGTH, data=slot))
    type_fields.append(gc.Field(value_field, gc.WIRE_LENGTH, data=_graph_value_payload(value_field, raw)))
    f110_fields = []
    if choice_index:
        f110_fields.append(gc.Field(1, gc.WIRE_VARINT, value=choice_index))
    f110_fields.append(gc.Field(2, gc.WIRE_LENGTH, data=gc.encode_fields(type_fields)))
    return gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=10000), gc.Field(2, gc.WIRE_VARINT, value=1), gc.Field(110, gc.WIRE_LENGTH, data=gc.encode_fields(f110_fields))])


def _encode_graph_record(item: dict, ledger: dict) -> gc.Field:
    nodes = item['nodes']
    edges = item['edges']
    values = item['values']
    graph_kind = item.get('graphKind', 20000)
    if graph_kind != 20000:
        return _encode_kind_graph_record(item, ledger)
    for ordinal, node in enumerate(nodes):
        if node['definitionId'] not in ledger['definitions']:
            raise CompileError(f"nodegraph: node[{ordinal}] definitionId {node['definitionId']} is not in the port ledger {NODEGRAPH_LEDGER}")
    plan_choices = _graph_plan_choices(item, ledger)
    upstream = plan_choices['upstream']
    mirrors = _graph_node_mirrors(item, ledger)
    pins: dict[tuple[int, int, int], dict] = {}

    def pin_state(node: int, kind: int, index: int) -> dict:
        return pins.setdefault((node, kind, index), {'param': None, 'serverType': None, 'decl': None, 'connections': []})
    for (pin_node, pin_kind, pin_index), choice in sorted(upstream.items()):
        pin_state(pin_node, pin_kind, pin_index)['decl'] = _graph_type_declaration(choice)
    for edge in edges:
        from_node = edge['from'] + 1
        to_node = edge['to'] + 1
        from_def = nodes[edge['from']]['definitionId']
        to_def = nodes[edge['to']]['definitionId']
        if (edge['fromKind'], edge['toKind']) == (2, 1):
            _ledger_port(ledger, from_def, 2, edge['fromIndex'])
            _ledger_port(ledger, to_def, 1, edge['toIndex'])
            pin_state(from_node, 2, edge['fromIndex'])['connections'].append(_graph_connection(to_node, 1, edge['toIndex']))
        else:
            _ledger_port(ledger, from_def, 4, edge['fromIndex'])
            target = pin_state(to_node, 3, edge['toIndex'])
            target['connections'].append(_graph_connection(from_node, 4, edge['fromIndex']))
            choice = _graph_generic_choice(ledger, to_def, 3, edge['toIndex'], from_def, 4, edge['fromIndex'], upstream=upstream, source_node=from_node)
            if choice is not None:
                target['decl'] = _graph_type_declaration(choice)
    for entry in values:
        node = entry['node'] + 1
        index = entry['portIndex']
        definition_id = nodes[entry['node']]['definitionId']
        port = _ledger_port(ledger, definition_id, 3, index)
        if not _is_generic_port(port):
            port_type = port.get('serverParamType')
            if port_type != entry['serverParamType']:
                raise CompileError(f"nodegraph: value on node {entry['node']} port {index} has serverParamType {entry['serverParamType']} but ledger port {definition_id} 3:{index} is {port_type}")
        state = pin_state(node, 3, index)
        if state['param'] is not None:
            raise CompileError(f'nodegraph: node {node} data input {index} carries two values')
        if state['connections']:
            raise CompileError(f'nodegraph: node {node} data input {index} receives a connection and a value; a value pin is never also connected')
        if state['decl'] is not None:
            raise CompileError(f'nodegraph: node {node} data input {index} carries both a value and a genericDeclarations entry; a pin.field 3 is one record')
        if _is_generic_port(port):
            choice = plan_choices['valueChoices'][node, 3, index]
            state['param'] = _graph_form_a_record(choice, entry['serverParamType'], GRAPH_VALUE_STORAGE[entry['serverParamType']][1], entry['value'], graph_kind=graph_kind)
        else:
            state['param'] = _graph_param_record(entry)
        state['serverType'] = entry['serverParamType']
    node_fields = []
    for ordinal, node in enumerate(nodes):
        index = ordinal + 1
        mirror = mirrors[ordinal]['mirrorDefinitionId']
        kind = _graph_kind_record(node['definitionId'], graph_kind)
        mirror_record = _graph_kind_record(mirror, graph_kind)
        fields = [gc.Field(GNODE_INDEX_FIELD, gc.WIRE_VARINT, value=index), gc.Field(GNODE_KIND_FIELD, gc.WIRE_LENGTH, data=kind), gc.Field(GNODE_KIND_MIRROR_FIELD, gc.WIRE_LENGTH, data=mirror_record)]
        for pin_node, pin_kind, pin_index in sorted((p for p in pins if p[0] == index)):
            state = pins[pin_node, pin_kind, pin_index]
            signature = _graph_pin_sig(pin_kind, pin_index)
            pin_fields = [gc.Field(1, gc.WIRE_LENGTH, data=signature), gc.Field(2, gc.WIRE_LENGTH, data=signature)]
            if state['param'] is not None:
                pin_fields.append(gc.Field(3, gc.WIRE_LENGTH, data=state['param']))
                pin_fields.append(gc.Field(4, gc.WIRE_VARINT, value=state['serverType']))
            elif state['decl'] is not None:
                pin_fields.append(state['decl'])
            for connection in state['connections']:
                pin_fields.append(gc.Field(5, gc.WIRE_LENGTH, data=connection))
            fields.append(gc.Field(GNODE_PIN_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(pin_fields)))
        if node['x']:
            fields.append(gc.Field(GNODE_X_FIELD, gc.WIRE_32BIT, value=_graph_float32_bits(node['x'])))
        if node['y']:
            fields.append(gc.Field(GNODE_Y_FIELD, gc.WIRE_32BIT, value=_graph_float32_bits(node['y'])))
        node_fields.append(gc.Field(GRAPH_NODE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(fields)))
    header = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=10000), gc.Field(2, gc.WIRE_VARINT, value=graph_kind), gc.Field(3, gc.WIRE_VARINT, value=21001), gc.Field(5, gc.WIRE_VARINT, value=item['graphId'])])
    body = gc.encode_fields([gc.Field(GRAPH_HEADER_FIELD, gc.WIRE_LENGTH, data=header), gc.Field(GRAPH_NAME_FIELD, gc.WIRE_LENGTH, data=item['name'].encode('utf-8'))] + node_fields)
    return gc.Field(GRAPH_ENTRY_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(GRAPH_RECORD_FIELD, gc.WIRE_LENGTH, data=body)]))


def _kind_ledger_port(ledger: dict, graph_kind: int, definition_id: int, kind: int, index: int) -> dict:
    port = ledger['kindPorts'].get((graph_kind, definition_id, kind, index))
    if port is None:
        raise CompileError(f'nodegraph: graphKind {graph_kind} definition {definition_id} has no ledger port {kind}:{index}')
    return port


def _kind_kind_record(kind_tuple: list) -> bytes:
    fields = [gc.Field(1, gc.WIRE_VARINT, value=kind_tuple[0]), gc.Field(2, gc.WIRE_VARINT, value=kind_tuple[1]), gc.Field(3, gc.WIRE_VARINT, value=kind_tuple[2])]
    if kind_tuple[3] is not None:
        fields.append(gc.Field(5, gc.WIRE_VARINT, value=kind_tuple[3]))
    return gc.encode_fields(fields)


def _kind_slot_bytes(server_type: int) -> bytes:
    return gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=2), gc.Field(KIND_SLOT_SUB_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(2, gc.WIRE_VARINT, value=server_type)]))])


def _kind_type_declaration(server_type: int) -> gc.Field:
    return gc.Field(GPIN_DECL_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(GPARAM_SLOT_FIELD, gc.WIRE_LENGTH, data=_kind_slot_bytes(server_type))]))


def _kind_param_record(entry: dict) -> bytes:
    server_type = entry['serverParamType']
    storage, value_field = GRAPH_VALUE_STORAGE[server_type]
    return gc.encode_fields([gc.Field(GPARAM_STORAGE_FIELD, gc.WIRE_VARINT, value=storage), gc.Field(GPARAM_SLOT_FIELD, gc.WIRE_LENGTH, data=_kind_slot_bytes(server_type)), gc.Field(value_field, gc.WIRE_LENGTH, data=_graph_value_payload(value_field, entry['value']))])


def _kind_node_extra(definition_id: int, graph_kind: int) -> list[gc.Field]:
    extra = GRAPH_KIND_NODE_EXTRA_FIELD.get((graph_kind, definition_id))
    if extra is None:
        return []
    number, value = extra
    if number == 8:
        return [gc.Field(8, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=value)]))]
    return [gc.Field(11, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=1), gc.Field(100, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=1)]))]))]


def _encode_kind_graph_record(item: dict, ledger: dict) -> gc.Field:
    graph_kind = item['graphKind']
    if graph_kind not in GRAPH_KIND_NODE_PLAN:
        raise CompileError('nodegraph: ' + GRAPH_KIND_NODE_REFUSAL.format(kind=graph_kind))
    nodes = item['nodes']
    edges = item['edges']
    values = item['values']
    kind_definitions = ledger['kindDefinitions'].get(graph_kind) or set()
    for ordinal, node in enumerate(nodes):
        if node['definitionId'] not in kind_definitions:
            raise CompileError(f"nodegraph: node[{ordinal}] definitionId {node['definitionId']} is not a graphKind {graph_kind} definition in the port ledger {NODEGRAPH_LEDGER}")
    mirrors = []
    for ordinal, node in enumerate(nodes):
        declaration = _kind_mirror_declaration(graph_kind, node['definitionId'], ())
        mirrors.append(declaration)
    pins: dict[tuple[int, int, int], dict] = {}

    def pin_state(node: int, kind: int, index: int) -> dict:
        return pins.setdefault((node, kind, index), {'param': None, 'serverType': None, 'decl': None, 'connections': []})
    for edge in edges:
        from_node = edge['from'] + 1
        to_node = edge['to'] + 1
        from_def = nodes[edge['from']]['definitionId']
        to_def = nodes[edge['to']]['definitionId']
        if (edge['fromKind'], edge['toKind']) == (2, 1):
            _kind_ledger_port(ledger, graph_kind, from_def, 2, edge['fromIndex'])
            _kind_ledger_port(ledger, graph_kind, to_def, 1, edge['toIndex'])
            pin_state(from_node, 2, edge['fromIndex'])['connections'].append(_graph_connection(to_node, 1, edge['toIndex']))
            continue
        source = _kind_ledger_port(ledger, graph_kind, from_def, 4, edge['fromIndex'])
        target = _kind_ledger_port(ledger, graph_kind, to_def, 3, edge['toIndex'])
        if _is_generic_port(target):
            raise CompileError(f"nodegraph: graphKind {graph_kind} data input definition {to_def} port 3:{edge['toIndex']} is generic; no non-20000 sample instantiates a generic data input over a generic output edge, so its f110 choice is refused rather than guessed")
        if _is_generic_port(source):
            raise CompileError(f"nodegraph: graphKind {graph_kind} data source definition {from_def} port 4:{edge['fromIndex']} is generic; a non-20000 generic output has no measured concrete type here")
        state = pin_state(to_node, 3, edge['toIndex'])
        state['connections'].append(_graph_connection(from_node, 4, edge['fromIndex']))
        state['decl'] = _kind_type_declaration(target.get('serverParamType'))
    for entry in values:
        node = entry['node'] + 1
        index = entry['portIndex']
        definition_id = nodes[entry['node']]['definitionId']
        port = _kind_ledger_port(ledger, graph_kind, definition_id, 3, index)
        state = pin_state(node, 3, index)
        if state['param'] is not None:
            raise CompileError(f'nodegraph: node {node} data input {index} carries two values')
        if state['connections']:
            raise CompileError(f'nodegraph: node {node} data input {index} receives a connection and a value; a value pin is never also connected')
        if _is_generic_port(port):
            raise CompileError(f'nodegraph: graphKind {graph_kind} definition {definition_id} pin 3:{index} is generic; the non-20000 generic-pin choice table is not measured, so the constant is refused rather than guessed')
        port_type = port.get('serverParamType')
        if port_type != entry['serverParamType']:
            raise CompileError(f"nodegraph: value on node {entry['node']} port {index} has serverParamType {entry['serverParamType']} but ledger port {definition_id} 3:{index} is {port_type}")
        storage, value_field = GRAPH_VALUE_STORAGE[entry['serverParamType']]
        state['param'] = _kind_param_record(entry)
        state['serverType'] = entry['serverParamType']
    node_fields = []
    for ordinal, node in enumerate(nodes):
        index = ordinal + 1
        mirror = mirrors[ordinal]
        fields = [gc.Field(GNODE_INDEX_FIELD, gc.WIRE_VARINT, value=index), gc.Field(GNODE_KIND_FIELD, gc.WIRE_LENGTH, data=_kind_kind_record([10001, graph_kind, 22000, node['definitionId']])), gc.Field(GNODE_KIND_MIRROR_FIELD, gc.WIRE_LENGTH, data=_kind_kind_record(mirror['kind']))]
        for pin_node, pin_kind, pin_index in sorted((p for p in pins if p[0] == index)):
            state = pins[pin_node, pin_kind, pin_index]
            signature = _graph_pin_sig(pin_kind, pin_index)
            pin_fields = [gc.Field(1, gc.WIRE_LENGTH, data=signature), gc.Field(2, gc.WIRE_LENGTH, data=signature)]
            if state['param'] is not None:
                pin_fields.append(gc.Field(3, gc.WIRE_LENGTH, data=state['param']))
                pin_fields.append(gc.Field(4, gc.WIRE_VARINT, value=state['serverType']))
            elif state['decl'] is not None:
                pin_fields.append(state['decl'])
            for connection in state['connections']:
                pin_fields.append(gc.Field(5, gc.WIRE_LENGTH, data=connection))
            fields.append(gc.Field(GNODE_PIN_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(pin_fields)))
        if node['x']:
            fields.append(gc.Field(GNODE_X_FIELD, gc.WIRE_32BIT, value=_graph_float32_bits(node['x'])))
        if node['y']:
            fields.append(gc.Field(GNODE_Y_FIELD, gc.WIRE_32BIT, value=_graph_float32_bits(node['y'])))
        fields.extend(_kind_node_extra(node['definitionId'], graph_kind))
        node_fields.append(gc.Field(GRAPH_NODE_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(fields)))
    header = gc.encode_fields([gc.Field(1, gc.WIRE_VARINT, value=10000), gc.Field(2, gc.WIRE_VARINT, value=graph_kind), gc.Field(3, gc.WIRE_VARINT, value=21001), gc.Field(5, gc.WIRE_VARINT, value=item['graphId'])])
    body_fields = [gc.Field(GRAPH_HEADER_FIELD, gc.WIRE_LENGTH, data=header), gc.Field(GRAPH_NAME_FIELD, gc.WIRE_LENGTH, data=item['name'].encode('utf-8'))] + node_fields
    for number, wire_type, value in GRAPH_KIND_BODY_FIELDS[graph_kind]:
        body_fields.append(gc.Field(number, wire_type, value=value))
    return gc.Field(GRAPH_ENTRY_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields([gc.Field(GRAPH_RECORD_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(body_fields))]))


def _insert_graph_record(blob: bytes, record: gc.Field) -> bytes:
    container = gc.decode_container(blob)
    top = gc.parse_fields(container.payload)
    indices = [i for i, f in enumerate(top) if f.number == NODEGRAPH_FIELD and f.wire_type == gc.WIRE_LENGTH]
    if len(indices) != 1:
        raise CompileError(f'nodegraph: root field {NODEGRAPH_FIELD} occurs {len(indices)} times; need exactly 1')
    index = indices[0]
    children = gc.parse_fields(top[index].data or b'')
    insert_at = next((i for i, f in enumerate(children) if f.number != GRAPH_ENTRY_FIELD), len(children))
    children.insert(insert_at, record)
    top[index] = gc.Field(NODEGRAPH_FIELD, gc.WIRE_LENGTH, data=gc.encode_fields(children))
    return gc.encode_container(gc.Container(subtype=container.subtype, payload=gc.encode_fields(top), version=container.version, magic=container.magic, trailer=container.trailer))


def _graph_message(field):
    if field is None or field.wire_type != gc.WIRE_LENGTH:
        return None
    try:
        return gc.parse_fields(field.data or b'')
    except gc.ContainerError:
        return None


def _graph_first(fields, number):
    for field in fields or []:
        if field.number == number:
            return field
    return None


def _graph_all(fields, number):
    return [field for field in fields or [] if field.number == number]


def _graph_varint(field):
    return field.value if field is not None and field.wire_type == gc.WIRE_VARINT else None


def _client_slot_tag(slot) -> int:
    if not slot:
        return 0
    if len(_graph_all(slot, 1)) != 1 or _graph_varint(_graph_first(slot, 1)) != 2:
        raise CompileError('expected a client type slot')
    subs = [s for s in slot if s.number in (KIND_SLOT_SUB_FIELD, _LEGACY_CLIENT_SLOT)]
    if len(subs) != 1 or _graph_all(slot, GPARAM_SLOT_TYPE_FIELD):
        raise CompileError('missing or conflicting client type descriptor')
    inner = _graph_message(subs[0]) or []
    if len(_graph_all(inner, 2)) != 1 or _graph_varint(_graph_first(inner, 2)) is None:
        raise CompileError('invalid client type descriptor')
    return _graph_varint(_graph_first(inner, 2))
