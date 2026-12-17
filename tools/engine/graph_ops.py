from __future__ import annotations
from contracts import load, pairs
import struct
from contextvars import ContextVar
from functools import lru_cache
import dictionary_values as dv
import gil_container as gc
import graph_mount as gm
import nodegraph_edges as edges
import nodegraph_edit as ng
_PRICE = {'dict': [{'key': {'uint': 1}, 'value': {'int': 8}}]}
OPS = {'graph.signal': {'description': '声明自定义信号。先声明，再分别 graph.create 监听图、发送图并挂载。20000 的监听节点 300001、发送节点 300000 '
                                 '均按 signal 名绑定。支持无参或单个 int 参数的声明与监听，参数从监听节点的数据输出 3 '
                                 '读取。发送端仅有定义和同类端口证据，仅限无参，需 experimental=true 允许实验写入。技能图发送须在 graph.create '
                                 "显式使用 typedSignal='lesson-v1'，此处不验证运行时送达。"},
 'graph.create': {'description': '追加节点图。graphKind 默认 20000，可选 20001、20002、20007。nodes 按 1 起编号，def 是节点定义 '
                                 'ID。inputs 的键是 0 起的输入端口序号。值输入须有常量或数据线。超限 297.4、698.6 和 256 的 3/4/6/7 '
                                 '可显式使用 {default:true}。edges 的 from/to 是 [节点编号, 端口序号]，kind 默认 exec，数据线填 '
                                 'data。服务端泛型常量用 {type, value}，泛型输出用 outputs 指定标量类型。超限实体图的 128 取列表元素可指定 '
                                 'outputs 为 {"0":"entity"}，输入 0 必须接实体列表，先检查长度再取值。以GUID查询实体 75 的输入 0 '
                                 '可直接填本关非静态实体的整数 ID，也可接 GUID 数据线。超限实体图 252 和 320 的输入 0 可填正整数元件 '
                                 'ID。元件能否创建需在游戏中确认。378 的输入 1 使用显式 {prefabId:正整数}。828 的输入 2 使用 '
                                 '{tabs:[{index:1,items:[1,2]}]}。客户端阵营和投射物元件 ID 为正整数，攻防标签使用 '
                                 "{labels:[字符串]}。761、762 的玩家序号列表使用 {list:[1]}。超限关卡可显式指定 schema='7.3'，697 "
                                 '的输入6接发起者，预瞄准查询类型填6810默认、6811当前或6812上一次成功，200038 的输入0使用 '
                                 '{effectConfigId:正整数}，输入4填特效资产。省略 schema 沿用旧端口。新增服务端节点使用 '
                                 "typedNew='7.3'。客户端泛型子集使用 "
                                 "typedClient='int32-v1'，提供整数、整数列表及整数键值字典，保留资源冲突和未验证项的提示。typedSignal='lesson-v1' "
                                 '支持 200124 无参或单个实体参数，300005 限无参且须 experimental=true。启动定时器 79 的输入 3 用 '
                                 '{"list":[1.0,2.0]} 提供正数秒数列表。枚举按检索结果的 options 填整数，运算符 op 必须与 '
                                 'requiredValue 一致，信号节点参考 graph.signal。字典示例里的道具、货币和商店序号请换成关卡实际配置。'},
 'graph.set_input': {'description': '替换已有节点的未连线常量。nodeId 为图中节点编号，index 为从 0 '
                                    '起的输入序号。拒绝覆盖数据线或重设泛型类型。只检查改动的输入。'},
 'graph.mount': {'description': '在具有节点图组件的实体上挂载本关的 20000 实体节点图。宿主为静态物件时运行效果未确认。'},
 'graph.unmount': {'description': '在具有节点图组件的实体上卸载本关的 20000 实体节点图。宿主为静态物件时运行效果未确认。'}}
_SERVER = {(2, 3): 'int', (6, 4): 'bool', (4, 5): 'float', (5, 6): 'string', (1, 20): 'config-id', (6, 14): 'enum', (6, 18): 'enum', (7, 12): 'vector3'}
_CLIENT = {(2, 3): 'int', (6, 5): 'bool', (4, 7): 'float', (5, 9): 'string', (6, 13): 'enum', (7, 11): 'vector3', (4, 5): 'float'}
_GENERIC = {name: pair for pair, name in _SERVER.items() if name not in ('enum', 'vector3')}
_PRICE_PINS = {(704, 4), (706, 3), (707, 3), (708, 3), (709, 3), (710, 3), (720, 1), (725, 1)}
_TAB_PIN = (828, 20000, 2)
_FILTER_LISTS = {(20001, 200050), (20002, 200050), (20007, 200312), (20001, 200110), (20002, 200110), (20007, 200302)}
_TAGGED_PREFAB = (378, 20000, 1)
_INT_LIST = {(8, 0), (70, 1), (252, 7), (632, 3), (632, 4), (632, 10), (635, 1), (743, 0), (757, 6), (761, 0), (762, 0), (771, 1), (800, 1), (801, 1), (802, 1), (825, 2)}
_CLIENT_IDS = {**{(200038, 20002, i): ('effect-config-id', 'effectConfigId', 1) for i in (0, 4)}, **{key: ('status-config-id', 'statusConfigId', 1) for key in ((200057, 20002, 2), (200058, 20002, 1), (200243, 20001, 1), (200243, 20002, 1), (200307, 20007, 1))}, **{(200259, k, 0): ('skill-variable-id', 'skillVariableId', 1) for k in (20001, 20002)}, **{(200275, k, 1): ('skill-config-id', 'skillConfigId', 1) for k in (20001, 20002)}}
_DEFAULT_INPUT = {(297, 20000, 4): (10003, 27), (698, 20000, 6): (10002, 11), (256, 20000, 3): (0, 1), (256, 20000, 4): (0, 1), (256, 20000, 6): (2, 3), (256, 20000, 7): (10002, 8)}
_PREFAB_PINS = {(252, 20000, 0), (256, 20000, 0), (320, 20000, 0)}


@lru_cache(maxsize=1)
def _compiler():
    import graph_encoder as module
    mirrors = module._kind_mirror()['byKey']
    table = {}
    for key, row in mirrors.items():
        if key[0] != 20000 or row['resolution'] != 'variant-choice':
            continue
        variants = []
        for variant in row['variants']:
            bindings = variant['bindings']
            pins = sorted(bindings, key=lambda key: tuple(map(int, key.split(':'))))
            variants.append((tuple((bindings[pin] for pin in pins)), variant['kind'][3]))
        table[key] = variants
    module._LEDGER_CACHE['catalog'] = {'table': table}
    return module


@lru_cache(maxsize=1)
def _base_specs():
    return load('specifications')
_schema = ContextVar('active_graph_schema', default=None)


def _specs():
    current = _schema.get()
    return current.specs if current else _base_specs()


def _ledger():
    current = _schema.get()
    return current.ledger if current else _compiler()._node_ledger()


def _port(definition, graph_kind, kind, index):
    c = _compiler()
    return c._kind_ledger_port(_ledger(), graph_kind, definition, kind, index)


@lru_cache(maxsize=1)
def _catalog_metadata():
    d = load('selectors')
    return (pairs(d['enums']), {tuple(k): tuple(v) for k, v in d['kernels']})


def _enums():
    current = _schema.get()
    return current.enums if current else _catalog_metadata()[0]


def _input_signature(d, kind, index):
    current = _schema.get()
    kernels = current.kernels if current else _catalog_metadata()[1]
    signature = kernels.get((d, kind, 3, index), (3, index))
    return _compiler()._graph_pin_sig(*signature)


def input_hint(definition_id: int, graph_kind: int, index: int) -> dict:
    port = _port(definition_id, graph_kind, 3, index)
    pair = (port['storageKind'], port['serverParamType'])
    literal = (_SERVER if graph_kind == 20000 else _CLIENT).get(pair)
    if graph_kind == 20000:
        if (definition_id, index, pair) == (75, 0, (1, 2)):
            literal = 'guid'
        if (definition_id, graph_kind, index) in _PREFAB_PINS and pair == (1, 21):
            literal = 'prefab-id'
        if pair == (10002, 10):
            literal = 'float-list'
        if pair == (10002, 8) and (definition_id, index) in _INT_LIST:
            literal = 'int-list'
        if pair == (10003, 27) and (definition_id, index) in _PRICE_PINS:
            literal = 'price-dict'
        if pair == (10003, 27) and (definition_id, graph_kind, index) == _TAB_PIN:
            literal = 'tab-dict'
        if pair == (10000, 0):
            literal = 'generic'
    elif pair == (1, 16) and port['name'] in ('投射物阵营', '阵营1', '阵营2'):
        literal = 'faction-id'
    elif (definition_id, graph_kind, index, pair) == (200052, 20002, 0, (1, 19)):
        literal = 'prefab-id'
    elif (graph_kind, index, pair) == (20002, 0, (1, 18)) and definition_id in (200257, 200258):
        literal = 'skill-variable-id'
    elif (definition_id, graph_kind, index, pair) == (200038, 20002, 0, (1, 18)):
        literal = 'effect-config-id'
    elif pair == (10002, 10) and port['name'] in ('攻击标签列表', '恢复标签列表'):
        literal = 'label-list'
    result = {'storageKind': pair[0], 'serverParamType': pair[1], 'literal': literal}
    if (graph_kind, definition_id) in _FILTER_LISTS and index == 0:
        result.update(minimum=1, maximum=10, hint='填写启用的筛选项数量，范围为 1 到 10。')
    typed = _CLIENT_IDS.get((definition_id, graph_kind, index))
    if typed and pair == (1, 18):
        result.update(typedLiteral=typed[0], example={typed[1]: typed[2]}, hint='按字段名称填写本关配置 ID。仅校验正整数和类型编码，需另查资源是否存在。')
    if 'elementEnum' in port:
        result['elementEnum'] = port['elementEnum']
    if (definition_id, graph_kind, index) == _TAGGED_PREFAB and pair == (1, 21):
        result.update(typedLiteral='prefab-id', example={'prefabId': 1})
    if (definition_id, graph_kind, index) in _DEFAULT_INPUT:
        result['beyondDefault'] = {'default': True}
    if literal == 'guid':
        result['hint'] = '填本关非静态实体的 entityId，非模板 ID。'
    elif literal == 'prefab-id':
        result['hint'] = '仅超限关卡可填元件 ID 正整数。此处不验证运行时元件是否存在。'
    elif literal == 'price-dict':
        result['example'] = _PRICE
    elif literal == 'faction-id':
        result['example'] = 1
    elif literal == 'skill-variable-id':
        result['hint'] = '引用已声明的技能变量配置 ID，此处只检查编码和范围。'
    elif literal == 'effect-config-id':
        result['hint'] = '使用 {effectConfigId:正整数} 指明配置 ID，7.3 的特效资产端口是 4。'
    elif literal == 'label-list':
        result['example'] = {'labels': ['普通']}
    elif literal == 'tab-dict':
        result['example'] = {'tabs': [{'index': 1, 'items': [1, 2]}]}
    elif literal == 'float-list':
        result['example'] = {'list': [1.0, 2.0]}
    elif literal == 'int-list':
        result['example'] = {'list': [1, 2] if index in (3, 4) or definition_id in (8, 743) else [1]}
    elif literal == 'vector3':
        result['example'] = {'vector3': [0, 1, 0]}
    elif literal == 'enum':
        choices = _enums().get((definition_id, graph_kind, 3, index))
        if choices:
            result.update({'enumStatus': 'known', **choices})
        else:
            result.update(literal=None, enumStatus='unknown', hint='枚举组未确定，不能安全地填整数或连接枚举线。')
    return result


def _keys(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError(f'expected object with required keys {required}, optional {optional}')


def _integer(value, label, low=0, high=4294967295):
    return dv.integer(value, label, low, high)


def _number(x):
    if type(x) not in (int, float) or not -1000000000.0 <= x <= 1000000000.0:
        raise ValueError('expected finite number in [-1e9,1e9]')
    return struct.unpack('<f', struct.pack('<f', x))[0]


def _scalar(slot, raw):
    if slot == 'string' and isinstance(raw, str) and ('\x00' not in raw):
        return raw
    if slot == 'bool' and isinstance(raw, bool):
        return raw
    if slot == 'float':
        return _number(raw)
    if slot == 'int':
        return _integer(raw, slot, -(1 << 31), (1 << 31) - 1)
    if slot in ('guid', 'prefab-id', 'faction-id', 'skill-variable-id', 'effect-config-id'):
        return _integer(raw, slot, 1)
    if slot in ('config-id', 'enum'):
        return _integer(raw, slot)
    raise ValueError(f'expected a {slot} literal')


def _v(n, number):
    return gc.Field(n, gc.WIRE_VARINT, value=number)


def _m(n, *children):
    return gc.Field(n, gc.WIRE_LENGTH, data=gc.encode_fields(children))


def _raw(n, blob):
    return gc.Field(n, gc.WIRE_LENGTH, data=blob)


def _text(n, value):
    return _raw(n, value.encode('utf-8'))


def _string(fields, number):
    return _one([f.data for f in fields if f.number == number and f.wire_type == 2], 'string').decode('utf-8')
_ROLES = ((300000, 20000), (300001, 20000), (200124, 20002))
_SIGNAL_ROLE = {definition: i for i, (definition, _) in enumerate(_ROLES[:2])}
_INT_OUTPUT = {'kind': 4, 'index': 3, 'direction': 'out', 'storageKind': 2, 'serverParamType': 3}


def _ref(field, role, ids):
    return _m(field, _v(1, 10001), _v(2, _ROLES[role][1]), _v(3, 22001), _v(5, ids[role]))


def _signal_def(name, index, ids, role, first_pin, parameter=None, parameter_pin=None):
    definition, kind = _ROLES[role]
    listener, client = (role == 1, role == 2)
    mirror = _m(2, _v(1, 10001), _v(2, kind), _v(3, 22000), _v(5, 2000)) if client else _ref(2, role, ids)
    header = _m(4, _ref(1, role, ids), mirror, _m(4), _v(5, index))
    ports = []
    if not listener:
        ports.append(_m(100, _v(2, 1), _m(3, _v(1, 1)), _m(4), _v(8, first_pin)))
    ports.append(_m(101, _v(2, 1), _m(3, _v(1, 2)), _m(4), _v(8, first_pin + len(ports))))
    meta_pin = first_pin + len(ports)
    if listener:
        for n in range(3):
            port = _port(definition, kind, 4, n)
            tag = port['serverParamType']
            storage = [_v(1, 1)] if n == 1 else []
            sig = _raw(3, _compiler()._graph_pin_sig(4, n))
            ports.append(_m(103, _text(1, port['name']), _v(2, 1), sig, _m(4, *storage, _v(3, tag), _v(4, tag)), _v(8, meta_pin + n + 1)))
    if parameter is not None:
        sig = _compiler()._graph_pin_sig(4, 3) if listener else _compiler()._graph_pin_sig(3, 0)
        ports.append(_m(103 if listener else 102, _text(1, parameter), _v(2, 1), _raw(3, sig), _m(4, _v(1, 2), _v(3, 3), _v(4, 3)), _v(8, parameter_pin)))
    label = _text(1, _port(definition, kind, 5, int(client))['name'])
    if client:
        ports.append(_m(106, _v(2, 1), _m(3, _v(1, 5)), _m(4, _v(1, 2), _v(4, 3)), _m(5, _v(1, 5), _v(2, 1), _m(100, _v(1, definition))), _v(8, meta_pin)))
        ports.append(_m(106, label, _v(2, 1), _m(3, _v(1, 5), _v(2, 1)), _m(4, _v(1, 5), _v(4, 9), _m(7, _v(1, 4))), _m(5, _v(1, 6), _v(2, 1)), _v(8, meta_pin + 1)))
    else:
        ports.append(_m(106, label, _m(4, _v(1, 5), _m(7, _v(1, 4))), _m(5, _v(1, 6), _v(2, 1)), _v(8, meta_pin)))
    category = 2 if listener else 1
    pair = _m(100 + category, _text(1, name), _ref(2, 0 if listener else 1, ids), _ref(3, 0 if client else 2, ids))
    return _m(2, _m(1, header, *ports, _m(107, _v(1, 1000 + category), pair), _text(200, _specs()[f'{definition}:{kind}']['name']), _v(203, category), _v(204, 8)))


def _signal_index(table):
    directory = dv.msg(table, 5) if any((f.number == 5 for f in table)) else []
    refs = [f.data for f in directory if f.number == 2]
    definitions, signals, indices, used_pins = ({}, {}, set(), set())
    for block in (f.children() for f in table if f.number == 2):
        body = dv.msg(block, 1)
        header = dv.msg(body, 4)
        uid = dv.num(dv.msg(header, 1), 5)
        if not uid or uid in definitions:
            raise ValueError('invalid or duplicate custom node definition ID')
        definitions[uid] = body
        for field in body:
            if 100 <= field.number <= 106:
                pin_id = dv.num(field.children(), 8)
                if not pin_id or pin_id in used_pins:
                    raise ValueError('invalid or duplicate custom pin ID')
                used_pins.add(pin_id)
    for entry in (f.children() for f in directory if f.number == 3):
        name, index = (_string(entry, 3), dv.num(entry, 6))
        if name in signals or not index or index in indices:
            raise ValueError('duplicate signal name or invalid index')
        indices.add(index)
        ids = [dv.num(dv.msg(entry, n), 5) for n in (1, 2, 7)]
        params = [f.children() for f in entry if f.number == 4]
        parameters = [{'name': _string(p, 1), 'typeId': dv.num(p, 2)} for p in params]
        if len({p['name'] for p in parameters}) != len(parameters):
            raise ValueError('duplicate signal parameter name')
        pins = []
        for role, uid in enumerate(ids):
            ref = _ref(1, role, ids)
            if uid not in definitions or refs.count(ref.data) != 1 or gc.encode_fields(dv.msg(entry, (1, 2, 7)[role])) != ref.data:
                raise ValueError('missing or ambiguous signal node definition')
            body = definitions[uid]
            header = dv.msg(body, 4)
            if dv.num(header, 5) != index or gc.encode_fields(dv.msg(header, 1)) != ref.data:
                raise ValueError('signal index or definition mismatch')
            binding = dv.msg(dv.msg(body, 107), 102 if role == 1 else 101)
            if _string(binding, 1) != name or gc.encode_fields(dv.msg(binding, 2)) != _ref(2, 0 if role == 1 else 1, ids).data or gc.encode_fields(dv.msg(binding, 3)) != _ref(3, 0 if role == 2 else 2, ids).data:
                raise ValueError('inconsistent signal links')
            listener = role == 1
            data_pins = [f.children() for f in body if f.number in (102, 103)]
            if len(data_pins) != len(params) + (3 if listener else 0):
                raise ValueError('signal parameter count mismatch')
            for j, param in enumerate(params):
                port = data_pins[j + (3 if listener else 0)]
                sig = (4, j + 3) if listener else (3, j)
                if dv.num(port, 8) != dv.num(param, 4 + role) or _string(port, 1) != parameters[j]['name'] or edges._signature(dv.msg(port, 3)) != sig:
                    raise ValueError('signal parameter pin mismatch')
                if parameters[j]['typeId'] == 3:
                    desc = dv.msg(port, 4)
                    if [dv.num(desc, k) for k in (1, 3, 4)] != [2, 3, 3] or dv.num(param, 3) != 1:
                        raise ValueError('invalid signal integer parameter')
            fixed = [f for f in body if f.number in (100, 101, 106)]
            if [f.number for f in fixed] != ([101, 106] if listener else [100, 101, 106, 106] if role == 2 else [100, 101, 106]):
                raise ValueError('incomplete signal control pins')
            pins.append({field.number: dv.num(field.children(), 8) for field in fixed})
        if any((f.number == 9 for f in entry)):
            ref = dv.msg(entry, 9)
            uid = dv.num(ref, 5)
            if uid in ids or uid not in definitions or refs.count(gc.encode_fields(ref)) != 1:
                raise ValueError('missing or ambiguous fourth signal reference')
            identity = gc.encode_fields(ref)
            header = dv.msg(definitions[uid], 4)
            if identity != gc.encode_fields(dv.msg(header, 1)) or dv.num(header, 5) != index or (dv.num(ref, 1), dv.num(ref, 2), dv.num(ref, 3)) != (10001, 20000, 22001):
                raise ValueError('invalid client-script sender identity')
            ids.append(uid)
            pins.append({f.number: dv.num(f.children(), 8) for f in definitions[uid] if f.number in (100, 101, 106)})
        signals[name] = {'name': name, 'index': index, 'definitionIds': ids, 'parameterCount': len(parameters), 'parameters': parameters, 'pins': pins}
    max_id = max([1610612736, *definitions, *(dv.num(f.children(), 5) for f in directory if f.number == 2)])
    return (signals, max_id, max(used_pins, default=0), max(indices, default=0))


def _table(data):
    fields = gc.parse_fields(gc.decode_container(data).payload)
    return dv.msg(fields, ng.NODEGRAPH_FIELD) if any((f.number == ng.NODEGRAPH_FIELD for f in fields)) else []


def inspect_signals(data):
    try:
        signals = _signal_index(_table(data))[0]
        return [{k: v for k, v in s.items() if k != 'pins'} for s in signals.values()]
    except (ValueError, TypeError) as error:
        return {'unsupported': str(error)}


def _declare_signal(data, op):
    _keys(op, ('op', 'name'), ('parameters',))
    name = _scalar('string', op['name'])
    if not name.strip():
        raise ValueError('empty signal name')
    params = op.get('parameters', [])
    if not isinstance(params, list) or len(params) > 1:
        raise ValueError('only a single int parameter is supported')
    parameter = None
    if params:
        _keys(params[0], ('name', 'type'))
        parameter = _scalar('string', params[0]['name'])
        if not parameter.strip() or params[0]['type'] != 'int':
            raise ValueError('expected a named int parameter')
    existing, _, stable = ng.read_level_table(data)
    children = _table(data)
    signals, last_id, last_pin, last_index = _signal_index(children)
    if not stable or name in signals:
        raise ValueError('unstable level or signal name already in use')
    last_id = max(last_id, max((n.definition_id or 0 for r in existing.records for n in r.nodes), default=0))
    if last_id + 3 > 1879048191 or max(last_pin + 12 + len(params) * 3, last_index + 1) > 4294967295:
        raise ValueError('custom ID space exceeded')
    index, ids = (last_index + 1, [last_id + i for i in (1, 2, 3)])
    defs = [_signal_def(name, index, ids, role, last_pin + start, parameter, last_pin + 13 + role) for role, start in enumerate((1, 4, 9))]
    directory = dv.msg(children, 5) if any((f.number == 5 for f in children)) else []
    directory.extend((_ref(2, role, ids) for role in range(3)))
    args = [_m(4, _text(1, parameter), _v(2, 3), _v(3, 1), *(_v(4 + i, last_pin + 13 + i) for i in range(3)))] if params else []
    directory.append(_m(3, _ref(1, 0, ids), _ref(2, 1, ids), _text(3, name), *args, _v(6, index), _ref(7, 2, ids)))
    others = [f for f in children if f.number != 5]
    for field in [*defs, _m(5, *sorted(directory, key=lambda f: f.number))]:
        others.insert(next((i for i, f in enumerate(others) if f.number > field.number), len(others)), field)
    container = gc.decode_container(data)
    top = gc.parse_fields(container.payload)
    if not any((f.number == ng.NODEGRAPH_FIELD for f in top)):
        top.append(_m(ng.NODEGRAPH_FIELD))
        top.sort(key=lambda f: f.number)
    top[ng._table_index(top)] = _m(ng.NODEGRAPH_FIELD, *others)
    result = ng._rebuild(container, gc.encode_fields(top))
    info = _signal_index(_table(result))[0][name]
    expected = [{'name': parameter, 'typeId': 3}] if params else []
    if info['index'] != index or info['definitionIds'] != ids or info['parameters'] != expected:
        raise ValueError('signal declaration mismatch')
    return (result, {**{k: v for k, v in info.items() if k != 'pins'}, 'runtimeVerified': False})


def _price(raw):
    _keys(raw, ('dict',))
    if not isinstance(raw['dict'], list) or not 1 <= len(raw['dict']) <= dv.LIMIT:
        raise ValueError('price dictionary requires 1..64 typed pairs')
    binding = _m(101, _v(1, 20), _v(2, 3), _v(4, 1), _v(5, 1))

    def descriptor(tag):
        return _m(4, _v(1, 1), _m(100, _v(1, tag), _v(2, 2), binding))
    seen = set()
    pairs = []
    for entry in raw['dict']:
        _keys(entry, ('key', 'value'))
        _keys(entry['key'], ('uint',))
        _keys(entry['value'], ('int',))
        key = _integer(entry['key']['uint'], 'currency config ID', 1)
        amount = _integer(entry['value']['int'], 'currency amount', 1, 2 ** 31 - 1)
        if key in seen:
            raise ValueError('duplicate price dictionary key')
        seen.add(key)
        k = _compiler()._graph_param_record({'serverParamType': 20, 'value': key})
        v = _compiler()._graph_param_record({'serverParamType': 3, 'value': amount})
        pairs.append(_m(1, _v(1, 10007), _v(2, 1), descriptor(25), _m(111, _raw(1, k), _raw(2, v))))
    return _m(3, _v(1, 10003), _v(2, 1), descriptor(27), _m(112, *pairs))


def _tab_dict(raw):
    _keys(raw, ('tabs',))
    if not isinstance(raw['tabs'], list) or not 1 <= len(raw['tabs']) <= dv.LIMIT:
        raise ValueError('expected 1..64 tab entries')
    binding = _m(101, _v(1, 3), _v(2, 8), _v(4, 1), _v(5, 1))

    def descriptor(tag):
        return _m(4, _v(1, 1), _m(100, _v(1, tag), _v(2, 2), binding))

    def integer(index):
        return _compiler()._graph_param_record({'serverParamType': 3, 'value': _integer(index, 'index', 0, 2 ** 31 - 1)})
    seen, pairs = (set(), [])
    for item in raw['tabs']:
        _keys(item, ('index', 'items'))
        key = integer(item['index'])
        if key in seen:
            raise ValueError('duplicate tab index')
        seen.add(key)
        if not isinstance(item['items'], list) or not 1 <= len(item['items']) <= dv.LIMIT:
            raise ValueError('expected 1..64 item indices')
        indices = [_raw(1, integer(i)) for i in item['items']]
        values = _m(2, _v(1, 10002), _v(2, 1), _m(4, _v(1, 1), _m(100, _v(1, 8))), _m(109, *indices))
        pairs.append(_m(1, _v(1, 10007), _v(2, 1), descriptor(25), _m(111, _raw(1, key), values)))
    return _m(3, _v(1, 10003), _v(2, 1), descriptor(27), _m(112, *pairs))


def _read_tab_dict(fields):

    def number(seq):
        return dv.num(dv.msg(seq, 102), 1, 0)
    rows = []
    for pair in dv.msg(fields, 112):
        data = dv.msg(pair.children(), 111)
        rows.append({'index': number(dv.msg(data, 1)), 'items': [number(v.children()) for v in dv.msg(dv.msg(data, 2), 109)]})
    raw = {'tabs': rows}
    if _tab_dict(raw).children() != fields:
        raise ValueError('invalid int -> int-list binding')
    return raw


def _labels(raw):
    _keys(raw, ('labels',))
    if not isinstance(raw['labels'], list) or len(raw['labels']) > 10:
        raise ValueError('expected at most 10 labels')
    c = _compiler()
    values = []
    for value in raw['labels']:
        if not _scalar('string', value).strip():
            raise ValueError('empty label')
        values.append(_m(1, _v(1, 5), _raw(4, c._kind_slot_bytes(9)), _raw(105, c._graph_value_payload(105, value))))
    return _m(3, _v(1, 10002), _raw(4, c._kind_slot_bytes(10)), _m(109, *values))


def _constant(definition, kind, index, raw):
    c = _compiler()
    hint = input_hint(definition, kind, index)
    slot, storage, tag = (hint['literal'], hint['storageKind'], hint['serverParamType'])
    if (kind, definition) in _FILTER_LISTS and index == 0:
        _integer(raw, '启用的筛选项数量', hint['minimum'], hint['maximum'])
    if hint.get('enumStatus') == 'unknown':
        raise ValueError(f'def {definition} input {index} has no known enum group')
    if hint.get('enumStatus') == 'conflict':
        raise ValueError(hint['hint'])
    tagged = hint.get('typedLiteral') == 'prefab-id'
    if tagged:
        _keys(raw, ('prefabId',))
        slot, raw = ('prefab-id', raw['prefabId'])
    config = _CLIENT_IDS.get((definition, kind, index)) if (storage, tag) == (1, 18) else None
    if config:
        _keys(raw, (config[1],))
        slot, raw = ('config-id', _integer(raw[config[1]], config[0], 1))
    if not slot or slot == 'generic':
        raise ValueError(f'def {definition} input {index} has no concrete literal codec, use a typed edge')
    if slot == 'price-dict':
        record, expected = (_price(raw), raw)
    elif slot == 'tab-dict':
        record, expected = (_tab_dict(raw), raw)
    elif slot == 'label-list':
        record, expected = (_labels(raw), raw)
    elif slot == 'int-list':
        _keys(raw, ('list',))
        if not isinstance(raw['list'], list) or not 1 <= len(raw['list']) <= dv.LIMIT:
            raise ValueError('expected a nonempty bounded selection list')
        minimum = 0 if definition == 632 else 1
        values = [_raw(1, c._graph_param_record({'serverParamType': 3, 'value': _integer(x, 'selection', minimum, 2 ** 31 - 1)})) for x in raw['list']]
        if definition != 8 and len(set(raw['list'])) != len(values):
            raise ValueError('duplicate selection')
        record = _m(3, _v(1, storage), _v(2, 1), _m(4, _v(1, 1), _m(100, _v(1, tag))), _m(109, *values))
        expected = raw
    elif slot == 'float-list':
        _keys(raw, ('list',))
        if not isinstance(raw['list'], list) or not raw['list']:
            raise ValueError('timer sequence requires a non-empty list')
        seconds = [_number(x) for x in raw['list']]
        if min(seconds) <= 0:
            raise ValueError('timer intervals must be positive')
        values = [_raw(1, c._graph_param_record({'serverParamType': 5, 'value': x})) for x in seconds]
        record = _m(3, _v(1, storage), _v(2, 1), _m(4, _v(1, 1), _m(100, _v(1, tag))), _m(109, *values))
        expected = {'list': seconds}
    else:
        if slot == 'vector3':
            _keys(raw, ('vector3',))
            if not isinstance(raw['vector3'], list) or len(raw['vector3']) != 3:
                raise ValueError('vector3 needs three numbers')
            xyz = [_number(x) for x in raw['vector3']]
            expected = {'vector3': xyz}
            coords = [gc.Field(i, gc.WIRE_32BIT, value=c._graph_float32_bits(x)) for i, x in enumerate(xyz, 1) if x]
            holder = _m(107, _m(1, *coords))
        else:
            expected = _scalar(slot, raw)
            if slot == 'enum' and expected not in {o['value'] for o in hint['options']}:
                raise ValueError(f"def {definition} input {index} expected {hint['enumName']} {hint['options']}")
            value = expected & (1 << 64) - 1 if slot == 'int' else expected
            holder = _raw(100 + storage, c._graph_value_payload(100 + storage, value))
        if kind == 20000:
            record = _m(3, _v(1, storage), _v(2, 1), _m(4, _v(1, 1), _m(100, _v(1, tag))), holder)
        else:
            extra = [_m(3, _v(1, 3), _m(102, _v(1, 50000)))] if (definition, kind, index) == (200052, 20002, 0) else []
            if (definition, kind) == (200038, 20002) and index in (0, 4):
                extra = [_m(3, _v(1, 1), _m(101, _v(1, 11)))]
            if definition in (200257, 200258, 200259) and index == 0 and ((storage, tag) == (1, 18)):
                extra = [_m(3, _v(1, 6), _m(104, _v(1, 4)))]
            record = _m(3, _v(1, storage), _v(2, 1), *extra, _raw(4, c._kind_slot_bytes(tag)), holder)
    signature = c._graph_pin_sig(3, index)
    if tagged:
        expected = {'prefabId': expected}
    if config:
        expected = {config[1]: expected}
    return (_m(4, _raw(1, signature), _raw(2, _input_signature(definition, kind, index)), record, _v(4, tag)), expected)


def _read_constant(node, kind, index):
    pin = _one([f for f in node.fields if f.number == 4 and _pin_key(f) == (3, index)], 'input')
    kids = pin.children()
    if any((f.number == 5 for f in kids)):
        raise ValueError('constant and connection on the same input')
    fields = dv.msg(kids, 3)
    if dv.num(fields, 1, 0) == 10000:
        fields = dv.msg(dv.msg(fields, 110), 2)
    storage = dv.num(fields, 1)
    tag = edges._slot_server_type(fields) if kind == 20000 else _compiler()._client_slot_tag(dv.msg(fields, 4))
    port = _port(node.definition_id, kind, 3, index)
    if not _compiler()._is_generic_port(port) and (storage, tag) != (port['storageKind'], port['serverParamType']):
        raise ValueError('input type mismatch on readback')
    key = (node.definition_id, kind, index)
    if kind != 20000 and (storage, tag) == (10002, 4):
        values = []
        for row in dv.msg(fields, 109):
            item = row.children()
            if (row.number, dv.num(item, 1), _compiler()._client_slot_tag(dv.msg(item, 4))) != (1, 2, 3):
                raise ValueError('invalid client int-list element')
            number = dv.num(dv.msg(item, 102), 1, 0)
            values.append(_scalar('int', number - (1 << 64) if number >= 1 << 63 else number))
        return values
    if key == _TAB_PIN:
        return _read_tab_dict(fields)
    if kind == 20000 and (node.definition_id, index) in _INT_LIST and ((storage, tag) == (10002, 8)):
        raw = {'list': [dv.num(dv.msg(row.children(), 102), 1, 0) for row in dv.msg(fields, 109)]}
        if _constant(*key, raw)[0] != pin:
            raise ValueError('incorrect selection list')
        return raw
    if kind != 20000 and (storage, tag) == (10002, 10):
        raw = {'labels': [_string(dv.msg(item.children(), 105), 1) for item in dv.msg(fields, 109)]}
        if _labels(raw).children() != fields:
            raise ValueError('unexpected client label record')
        return raw
    if key == _TAGGED_PREFAB or (kind != 20000 and (storage, tag) in ((1, 16), (1, 18), (1, 19))):
        value = dv.num(dv.msg(fields, 101), 1)
        raw = {'prefabId': value} if key == _TAGGED_PREFAB else value
        if key in _CLIENT_IDS:
            raw = {_CLIENT_IDS[key][1]: value}
        if pin != _constant(*key, raw)[0]:
            raise ValueError('unexpected ID encoding')
        return raw
    if key == (75, 20000, 0) or key in _PREFAB_PINS:
        slot = 'prefab-id' if key in _PREFAB_PINS else 'guid'
        value = _scalar(slot, dv.num(dv.msg(fields, 101), 1))
        if pin != _constant(*key, value)[0]:
            raise ValueError(f'unexpected {slot} pin encoding')
        return value
    if storage == 10003:
        d = dv.read_dictionary(fields)
        for obj, typ in [(d, 27)] + [(pair, 25) for pair in d['pairs']]:
            if (obj['serverType'], obj['implementation'], obj['keyServerType'], obj['valueServerType'], obj['isValueSet']) != (typ, 2, 20, 3, 1):
                raise ValueError('bad dictionary type descriptor')
        return {'dict': [{'key': p['key']['tagged'], 'value': p['value']['tagged']} for p in d['pairs']]}
    if (storage, tag) == (10002, 10):
        seconds = []
        for item in dv.msg(fields, 109):
            inner = item.children()
            if (item.number, dv.num(inner, 1), dv.num(inner, 2), edges._slot_server_type(inner)) != (1, 4, 1, 5):
                raise ValueError('bad timer interval descriptor')
            seconds.append(ng._float32(_one(dv.msg(inner, 104), 'timer interval')))
        return {'list': seconds}
    if storage == 7:
        coords = dv.msg(dv.msg(fields, 107), 1)
        return {'vector3': [ng._float32(ng._first(coords, i)) or 0.0 for i in (1, 2, 3)]}
    v = _one([p for p in edges.parse_values(node) if p.port_index == index], 'value').value
    if storage == 2 and v >= 1 << 63:
        return v - (1 << 64)
    return v


def _one(items, label):
    if len(items) != 1:
        raise ValueError(f'expected one {label}, got {len(items)}')
    return items[0]


def _pin_key(pin):
    return edges._signature(dv.msg(pin.children(), 1))


def _index(key):
    if not isinstance(key, str) or not key.isascii() or (not key.isdecimal()) or (str(int(key)) != key):
        raise ValueError('input/output keys must be canonical decimal port numbers')
    return int(key)


def _definition(node, kind, mode):
    definition = _integer(node, 'def', 1)
    spec = _specs().get(f'{definition}:{kind}')
    if spec is None or spec['mode'] not in ('both', mode):
        raise ValueError(f'def {definition} is not a known {kind} node in {mode} mode')
    if kind == 20000 and definition in _SIGNAL_ROLE:
        return spec
    if (definition, kind) == _ROLES[2]:
        raise ValueError('skill signal instances have no verified binding format')
    mirror = _compiler()._kind_mirror()['byKey'].get((kind, definition))
    if not mirror or mirror['resolution'] == 'none':
        raise ValueError(f'def {definition} has no known mirror declaration')
    return spec


def _mode(data):
    return 'classic' if any((f.number == 42 for f in gc.parse_fields(gc.decode_container(data).payload))) else 'beyond'


def _plan(op, mode, signals=None):
    _keys(op, ('op', 'name', 'graphId', 'nodes'), ('graphKind', 'edges'))
    kind = _integer(op.get('graphKind', 20000), 'graphKind')
    if kind not in (20000, 20001, 20002, 20007):
        raise ValueError('graphKind has no typed node writer')
    if not isinstance(op['name'], str) or not op['name'].strip() or '\x00' in op['name']:
        raise ValueError('expected a non-empty graph name')
    if not isinstance(op['nodes'], list) or not op['nodes'] or (not isinstance(op.get('edges', []), list)):
        raise ValueError('nodes must be a nonempty array and edges an array')
    nodes, specs, values, links = ([], [], [], [])
    pins, constants, outputs = ({}, {}, {})
    bindings = {}
    omitted = set()
    generic_links = {}
    for i, item in enumerate(op['nodes']):
        _keys(item, ('def',), ('x', 'y', 'inputs', 'outputs', 'signal', 'experimental'))
        spec = _definition(item['def'], kind, mode)
        role = _SIGNAL_ROLE.get(item['def'])
        if role is None:
            if 'signal' in item or 'experimental' in item:
                raise ValueError('signal and experimental are only allowed on signal nodes')
        else:
            name = item.get('signal')
            if not isinstance(name, str) or name not in (signals or {}):
                raise ValueError(f'node {i + 1} needs a signal declared via graph.signal')
            binding = signals[name]
            if role == 0:
                if item.get('experimental') is not True or binding['parameterCount']:
                    raise ValueError('signal send requires experimental=true and no parameters')
            elif 'experimental' in item:
                raise ValueError('experimental is only allowed on signal send')
            elif [p['typeId'] for p in binding['parameters']] not in ([], [3]):
                raise ValueError('listener only supports no parameters or one int')
            bindings[i] = binding
        specs.append(spec)
        decls = []
        node = {'definitionId': item['def'], 'x': _number(item.get('x', i % 8 * 300)), 'y': _number(item.get('y', i // 8 * 420)), 'genericDeclarations': decls}
        nodes.append(node)
        if not all((isinstance(item.get(key, {}), dict) for key in ('inputs', 'outputs'))):
            raise ValueError('inputs and outputs must be objects keyed by port index')
        for key, name in item.get('outputs', {}).items():
            index = _index(key)
            port = _port(item['def'], kind, 4, index)
            if (mode, kind, item['def'], index, name) == ('beyond', 20000, 128, 0, 'entity'):
                storage, tag = (0, 1)
            elif kind != 20000 or port['storageKind'] != 10000 or (not isinstance(name, str)) or (name not in _GENERIC):
                raise ValueError('outputs only declares server generic scalar pins')
            else:
                storage, tag = _GENERIC[name]
            decls.append({'kind': 4, 'index': index, 'storage': storage, 'serverParamType': tag})
            outputs[i, index] = tag
        for key, raw in item.get('inputs', {}).items():
            index = _index(key)
            if isinstance(raw, dict) and set(raw) == {'default'}:
                pin = (item['def'], kind, index)
                port = _port(*pin[:2], 3, index)
                if raw['default'] is not True or mode != 'beyond' or _DEFAULT_INPUT.get(pin) != (port['storageKind'], port['serverParamType']):
                    raise ValueError('此端口不支持显式使用原生默认值')
                omitted.add((i, index))
                continue
            if ((item['def'], kind, index) in _PREFAB_PINS or (item['def'], kind, index) == _TAGGED_PREFAB) and mode != 'beyond':
                raise ValueError('元件 ID 常量仅支持超限关卡')
            if input_hint(item['def'], kind, index)['literal'] == 'generic':
                _keys(raw, ('type', 'value'))
                slot = raw['type']
                if not isinstance(slot, str) or slot not in _GENERIC:
                    raise ValueError('unknown generic scalar type')
                expected = _scalar(slot, raw['value'])
                values.append({'node': i, 'portIndex': index, 'slot': slot, 'serverParamType': _GENERIC[slot][1], 'value': {slot: expected}})
            else:
                pins[i, index], expected = _constant(item['def'], kind, index, raw)
            constants[i, index] = expected
    drivers = set(constants) | omitted
    for link in op.get('edges', []):
        _keys(link, ('from', 'to'), ('kind',))
        edge = {}
        style = link.get('kind', 'exec')
        if style not in ('exec', 'data'):
            raise ValueError('edge kind must be exec or data')
        ports = []
        for end, pin_kind in zip(('from', 'to'), (2, 1) if style == 'exec' else (4, 3)):
            position = link[end]
            if not isinstance(position, list) or len(position) != 2:
                raise ValueError('edge endpoints must be [nodeId, portIndex]')
            n = _integer(position[0], 'edge node', 1, len(nodes)) - 1
            index = _integer(position[1], 'edge index')
            edge[end], edge[end + 'Kind'], edge[end + 'Index'] = (n, pin_kind, index)
            definition = nodes[n]['definitionId']
            if (definition, pin_kind, index) == (300001, 4, 3) and bindings[n]['parameterCount']:
                ports.append(_INT_OUTPUT)
            else:
                ports.append(_port(definition, kind, pin_kind, index))
        if style == 'data':
            dest = (edge['to'], edge['toIndex'])
            if dest in drivers:
                raise ValueError(f'input on node {dest[0] + 1} port {dest[1]} already has a value or driver')
            drivers.add(dest)
            source = outputs.get((edge['from'], edge['fromIndex']), ports[0]['serverParamType'])
            target = ports[1]['serverParamType']
            if not source or (target and source != target) or (not target and ports[1]['storageKind'] != 10000):
                raise ValueError(f'incompatible or unresolved data edge {link}: {source} -> {target}')
            if source == 27:
                raise ValueError('a dictionary edge needs a proven key/value binding, use a typed price literal')
            if 'elementEnum' in ports[1] and (not _schema.get().compatible_elements(ports[0].get('elementEnum'), ports[1]['elementEnum'])):
                raise ValueError('incompatible list element enum')
            if kind == 20000 and mode == 'beyond' and _compiler()._is_generic_port(ports[1]):
                generic_links[dest] = source
            if target in ((14, 18) if kind == 20000 else (13,)) and ports[1]['storageKind'] == 6:
                enum = _enums()
                left = enum.get((nodes[edge['from']]['definitionId'], kind, 4, edge['fromIndex']))
                right = enum.get((nodes[edge['to']]['definitionId'], kind, 3, edge['toIndex']))
                if right and ('requiredValue' in right or right.get('enumStatus') == 'conflict'):
                    raise ValueError('operator inputs require their declared constant')
                if not left or not right or left['enumGroupId'] != right['enumGroupId']:
                    raise ValueError('unknown or incompatible enum groups')
        links.append(edge)
    for i, spec in enumerate(specs):
        missing = [(p['index'], p['name']) for p in spec['valueInputs'] if (i, p['index']) not in drivers]
        if missing:
            raise ValueError(f"node {i + 1} def {spec['definitionId']} missing inputs {missing}. Supply literals or data edges")
        if spec['definitionId'] == 256 and kind == 20000 and ((i, 6) in omitted) and (constants.get((i, 5)) is not False):
            raise ValueError('省略投射物等级时必须明确关闭覆写等级')
        if spec['definitionId'] == 128 and outputs.get((i, 0)) == 1 and (generic_links.get((i, 0)) != 13):
            raise ValueError('node 128 entity output requires an entity-list data edge')
    plan = _compiler()._parse_nodegraph([{'graphId': op['graphId'], 'graphKind': kind, 'name': op['name'], 'nodes': nodes, 'edges': links, 'values': values}])[0]
    for value in plan['values']:
        if value['slot'] == 'int':
            value['value'] &= (1 << 64) - 1
    plan['omittedInputs'] = sorted(omitted)
    plan['signalBindings'] = bindings
    plan['genericLinks'] = generic_links
    return (plan, pins, constants)


def _insert_pins(node, pins, graph_kind, generic_links):
    fields = node.children()
    definition = dv.num(dv.msg(fields, 2), 5)
    all_pins = {}
    for pin in (f for f in fields if f.number == 4):
        key = _pin_key(pin)
        if key in all_pins:
            raise ValueError('duplicate encoded pin')
        if key[0] == 3:
            kernel = _input_signature(definition, graph_kind, key[1])
            pin = _m(4, *(_raw(2, kernel) if part.number == 2 else part for part in pin.children()))
        if graph_kind != 20000 and key[0] == 3 and _schema.get():
            children = pin.children()
            if any((f.number == 5 for f in children)):
                tag = _port(definition, graph_kind, *key)['serverParamType']
                slot = dv.msg(dv.msg(children, 3), 4)
                if _compiler()._client_slot_tag(slot) != tag or not tag:
                    raise ValueError('client data wire disagrees with the declared type')
                if not any((f.number == 4 for f in children)):
                    pin = _m(4, *(f for f in children if f.number != 5), _v(4, tag), *(f for f in children if f.number == 5))
        if graph_kind == 20000 and key[0] == 3:
            info = _port(definition, graph_kind, *key)
            children = pin.children()
            if any((f.number == 5 for f in children)):
                if _compiler()._is_generic_port(info):
                    tag = generic_links.get((dv.num(fields, 1) - 1, key[1]))
                    if tag is not None:
                        bound = dv.msg(dv.msg(dv.msg(children, 3), 110), 2)
                        if edges._slot_server_type(bound) != tag:
                            raise ValueError('generic input disagrees with source type')
                else:
                    tag = info['serverParamType']
                if tag is not None and (not any((f.number == 4 for f in children))):
                    pin = _m(4, *(f for f in children if f.number != 5), _v(4, tag), *(f for f in children if f.number == 5))
        all_pins[key] = pin
    for index, pin in pins.items():
        if (3, index) in all_pins:
            raise ValueError('cannot overwrite a connection or declaration with a constant')
        all_pins[3, index] = pin
    return _m(3, *(f for f in fields if f.number < 4), *(all_pins[key] for key in sorted(all_pins)), *(f for f in fields if f.number > 4))


def _record(data, graph_id):
    table, _, exact = ng.read_level_table(data)
    if not exact:
        raise ValueError('level graph table is not byte-stable')
    return _one([r for r in table.records if r.graph_id == graph_id], f'graph {graph_id}')


def _bind_signal(node, role, signal):
    ids = signal['definitionIds']
    pins = signal['pins'][role]
    fields = node.children()
    run = []
    for field in fields:
        if field.number != 4:
            continue
        if _pin_key(field) != (2, 0):
            raise ValueError('unresolved signal pin')
        run.append(_m(4, *field.children(), _v(7, pins[101])))
    name = _m(4, _m(1, _v(1, 5)), _m(3, _v(1, 5), _v(2, 1), _m(4, _v(1, 1), _m(100)), _m(105, _text(1, signal['name']))), _m(6, _v(1, 6), _v(2, 1)), _v(7, pins[106]))
    return _m(3, dv.one(fields, 1, 0), _ref(2, role, ids), _ref(3, role, ids), *run, name, *(f for f in fields if f.number in (5, 6)), _v(9, signal['index']))


def _read_signal(node, role, signal):
    fields = node.fields
    ids = signal['definitionIds']
    if dv.num(fields, 9) != signal['index'] or any((dv.one(fields, k, 2).data != _ref(k, role, ids).data for k in (2, 3))):
        raise ValueError('signal reference mismatch')
    pins = signal['pins'][role]
    name = _one([f.children() for f in fields if f.number == 4 and _pin_key(f) == (5, 0)], 'signal name')
    if dv.num(name, 7) != pins[106] or _string(dv.msg(dv.msg(name, 3), 105), 1) != signal['name']:
        raise ValueError('signal name pin mismatch')
    for f in fields:
        if f.number == 4 and _pin_key(f) == (2, 0) and (dv.num(f.children(), 7) != pins[101]):
            raise ValueError('signal execution pin mismatch')
    return {'nodeId': node.index, 'signal': signal['name'], 'index': signal['index'], 'definitionId': node.definition_id, 'role': 'listen' if role else 'send', 'experimental': role == 0}


def _check_created(data, plan, constants):
    record = _record(data, plan['graphId'])
    kind = plan['graphKind']
    if (record.name, record.header[2], len(record.nodes)) != (plan['name'], kind, len(plan['nodes'])):
        raise ValueError('graph name, kind or count changed on readback')
    actual_edges = []
    bindings = []
    for i, (node, expected) in enumerate(zip(record.nodes, plan['nodes'])):
        definition = expected['definitionId']
        if i in plan['signalBindings']:
            signal = plan['signalBindings'][i]
            role = _SIGNAL_ROLE[definition]
            definition = signal['definitionIds'][role]
            bindings.append(_read_signal(node, role, signal))
        if (node.index, node.definition_id, node.x or 0, node.y or 0) != (i + 1, definition, expected['x'], expected['y']):
            raise ValueError(f'graph node {i + 1} changed on readback')
        for edge in edges.parse_connections(node):
            if not edge.signature_mirrored:
                raise ValueError('connection has inconsistent pin signatures')
            actual_edges.append((edge.source_node, edge.source_kind, edge.source_index, edge.target_node, edge.target_kind, edge.target_index))
    planned = [(e['from'] + 1, e['fromKind'], e['fromIndex'], e['to'] + 1, e['toKind'], e['toIndex']) for e in plan['edges']]
    if sorted(actual_edges) != sorted(planned):
        raise ValueError('graph edge readback mismatch')
    for (i, index), tag in plan['genericLinks'].items():
        pin = _one([p for p in record.nodes[i].fields if p.number == 4 and _pin_key(p) == (3, index)], 'connected generic input')
        if dv.num(pin.children(), 4, 0) != tag:
            raise ValueError(f'node {i + 1} input {index} connected type mismatch')
    for i, index in plan.get('omittedInputs', ()):
        if any((p.number == 4 and _pin_key(p) == (3, index) for p in record.nodes[i].fields)):
            raise ValueError(f'node {i + 1} input {index} expected absent native default')
    for (i, index), value in constants.items():
        if _read_constant(record.nodes[i], kind, index) != value:
            raise ValueError(f'node {i + 1} input {index} readback mismatch')
    return {'graphId': record.graph_id, 'name': record.name, 'graphKind': kind, 'nodes': len(record.nodes), 'edges': len(actual_edges), 'constants': len(constants), **({'signalBindings': bindings} if bindings else {}), 'runtimeVerified': False}


def _check_guid_targets(data, ids):
    if not ids:
        return
    import entity_geometry
    import world_ops
    records = entity_geometry.read_entity_records_blob(data)
    for key in ids:
        target = _one([r for r in records if r.entity_id == key], f'entity GUID {key}')
        if world_ops.inspect_object(target)['static']:
            raise ValueError(f'GUID {key} 指向静态物件，请选动态物件')


@lru_cache(maxsize=3)
def _special_module(name):
    if name == 'node_build_dictionary':
        import node_build_dictionary
        return node_build_dictionary
    if name == 'combat_installed':
        import combat_installed
        return combat_installed
    if name == 'world_nodes':
        import world_nodes
        return world_nodes
    raise ValueError('unknown graph extension')


def _typed_server():
    return _special_module('node_build_dictionary')


def _create(data, op):
    c = _compiler()
    if op['graphId'] == gc.parse_level(gc.decode_container(data).payload).level_id:
        raise ValueError('graphId conflicts with the level ID')
    if op.get('graphKind', 20000) == 20000 and (not 1073741825 <= op['graphId'] <= 1077936127):
        raise ValueError('entity graphId must be in 0x40000001..0x403fffff')
    table, _, exact = ng.read_level_table(data)
    if not exact or op['graphId'] in table.graph_ids:
        raise ValueError('level does not round-trip or graphId already exists')
    if 'typedNew' in op:
        import graph73_delta
        return graph73_delta.create_new(data, op)
    if 'typedSignal' in op:
        import graph73_signal
        return graph73_signal.create(data, op)
    if 'typedServer' in op and op.get('graphKind', 20000) == 20000:
        return _typed_server().create(data, op)
    if op.get('typedClient') in ('float-struct-v1', 'entry-v1'):
        return _typed_server().create(data, op)
    if 'typedClient' in op:
        import graph73_client
        return graph73_client.create(data, op)
    signals = None
    if isinstance(op.get('nodes'), list) and any((isinstance(n, dict) and 'signal' in n for n in op['nodes'])):
        signals = _signal_index(_table(data))[0]
    plan, pins, constants = _plan(op, _mode(data), signals)
    if plan['graphKind'] == 20000:
        _check_guid_targets(data, {value for (i, port), value in constants.items() if port == 0 and plan['nodes'][i]['definitionId'] == 75})
    ledger = _ledger()
    if any((s['parameterCount'] for s in plan['signalBindings'].values())):
        ledger = {**ledger, 'ports': {**ledger['ports'], (300001, 4, 3): _INT_OUTPUT}}
    entry = c._encode_graph_record(plan, ledger)
    fields = dv.msg(entry.children(), 1)
    by_node = [{} for _ in plan['nodes']]
    for (i, index), pin in pins.items():
        by_node[i][index] = pin
    for i, node in enumerate(fields):
        if node.number == 3:
            node_id = dv.num(node.children(), 1)
            fields[i] = _insert_pins(node, by_node[node_id - 1], plan['graphKind'], plan['genericLinks'])
            if node_id - 1 in plan['signalBindings']:
                role = _SIGNAL_ROLE[plan['nodes'][node_id - 1]['definitionId']]
                fields[i] = _bind_signal(fields[i], role, plan['signalBindings'][node_id - 1])
    if not any((f.number == ng.NODEGRAPH_FIELD for f in gc.parse_fields(gc.decode_container(data).payload))):
        container = gc.decode_container(data)
        top = gc.parse_fields(container.payload) + [_m(ng.NODEGRAPH_FIELD)]
        top.sort(key=lambda f: f.number)
        data = ng._rebuild(container, gc.encode_fields(top))
    result = c._insert_graph_record(data, _m(1, _m(1, *fields)))
    return (result, _check_created(result, plan, constants))


def _set_input(data, op):
    _keys(op, ('op', 'graphId', 'nodeId', 'index', 'value'))
    graph_id = op['graphId']
    node_id = _integer(op['nodeId'], 'nodeId', 1)
    index = _integer(op['index'], 'index')
    record = _record(data, graph_id)
    kind = record.header[2]
    node = _one([n for n in record.nodes if n.index == node_id], 'target node')
    definition = _definition(node.definition_id, kind, _mode(data))
    if ((node.definition_id, kind, index) in _PREFAB_PINS or (node.definition_id, kind, index) == _TAGGED_PREFAB) and _mode(data) != 'beyond':
        raise ValueError('元件 ID 常量仅支持超限关卡')
    for source in record.nodes:
        for edge in edges.parse_connections(source):
            if (edge.target_node, edge.target_kind, edge.target_index) == (node_id, 3, index):
                raise ValueError('refusing to overwrite an input driven by a data edge')
    replacement, expected = _constant(node.definition_id, kind, index, op['value'])
    if (node.definition_id, kind, index) == (75, 20000, 0):
        _check_guid_targets(data, {expected})
    target = (3, index)
    existing = [pin for pin in node.fields if pin.number == 4 and _pin_key(pin) == target]
    if existing:
        old = _one(existing, 'target pin')
        if any((field.number not in (1, 2, 3, 4) for field in old.children())):
            raise ValueError('refusing to overwrite a data edge or extended input')
        if (node.definition_id, kind) == (200038, 20002) and index in (0, 4):
            if dv.one(old.children(), 2, 2).data != _input_signature(node.definition_id, kind, index) or dv.num(old.children(), 4) != _port(node.definition_id, kind, 3, index)['serverParamType']:
                raise ValueError('effect input version mismatch, check the selected schema')
        updated = [replacement if f is old else f for f in node.fields]
    else:
        updated = [f for f in node.fields if f.number <= 4] + [replacement] + [f for f in node.fields if f.number > 4]
    raw = [_m(3, *updated) if f.number == 3 and dv.num(f.children(), 1) == node_id else f for f in record.raw]
    container = gc.decode_container(data)
    top = gc.parse_fields(container.payload)
    i = ng._table_index(top)
    children = top[i].children()
    wrappers = [(j, entry.children()) for j, entry in enumerate(children) if entry.number == 1]
    j, wrapper = _one([(j, w) for j, w in wrappers if any((f.number == 1 and f.children() == record.raw for f in w))], 'graph wrapper')
    _one([f for f in wrapper if f.number == 1], 'record body')
    children[j] = _m(1, *(_m(1, *raw) if f.number == 1 else f for f in wrapper))
    top[i] = _m(10, *children)
    result = ng._rebuild(container, gc.encode_fields(top))
    node_after = _one([n for n in _record(result, graph_id).nodes if n.index == node_id], 'target node')
    got = _read_constant(node_after, kind, index)
    if got != expected:
        raise ValueError('graph input readback mismatch')
    return (result, {'graphId': graph_id, 'nodeId': node_id, 'def': definition['definitionId'], 'index': index, 'value': got, 'runtimeVerified': False})


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    if 'schema' in op:
        import graph73_delta
        return graph73_delta.apply(data, op)
    action = op.get('op')
    if action == 'graph.signal':
        return _declare_signal(data, op)
    graph_id = _integer(op.get('graphId'), 'graphId', 1)
    if action == 'graph.create':
        return _create(data, op)
    if action == 'graph.set_input':
        return _set_input(data, op)
    if action not in ('graph.mount', 'graph.unmount'):
        raise ValueError(f'unknown graph operation {action}')
    _keys(op, ('op', 'graphId', 'entityId'))
    entity_id = _integer(op['entityId'], 'entityId', 1)
    if _record(data, graph_id).header[2] != 20000:
        raise ValueError('entity mount requires an entity graph (graphKind 20000)')
    writer = gm.mount if action == 'graph.mount' else gm.unmount
    result, facts = writer(data, entity_id, graph_id)
    problems = gm.verify_edit(data, result, entity_id, facts['byteDelta'], facts['mountedAfter'])
    if problems:
        raise ValueError(str(problems))
    report = {'graphId': graph_id, 'entityId': entity_id, 'mounted': facts['mountedAfter'], 'runtimeVerified': False}
    if action == 'graph.mount':
        import entity_geometry
        import world_ops
        host = _one([e for e in entity_geometry.read_entity_records_blob(result) if e.entity_id == entity_id], 'graph host')
        report['hostStatic'] = world_ops.inspect_object(host)['static']
        if report['hostStatic']:
            report['warning'] = '宿主为静态物件。已读回挂载记录，尚未确认该物件在游戏中能触发节点图。'
    return (result, report)
