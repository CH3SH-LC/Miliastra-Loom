from __future__ import annotations
import hashlib
import math
import re
import entity_appearance as appearance
import entity_component_copy as components
import entity_geometry as geometry
import entity_node as sockets
import entity_remark as remarks
import entity_sound as sounds
import entity_unittag as tags
import gil_container as gil
import graph_mount
import nodegraph_edges
SOUND_IDS = (14, 100, 110, 112, 113, 115, 116, 130, 133, 140, 142, 200, 201, 202, 203, 210, 220, 230, 231, 240, 300, 601, 900)
PLAYER_EVENTS = {'allDown': 284, 'recovered': 285, 'allRevived': 286, 'teleported': 289, 'interaction': 826}
ATTENUATION = {'linear': 3400, 'fastThenSlow': 3401, 'slowThenFast': 3402}
OPS = {'entity.sound': {'description': '写实体音效属性。slot 从 0 起，新建属性需指定 distance，写入两个距离数值。此 ID 只用于实体属性。',
                  'required': ['entityId', 'soundId'],
                  'optional': ['distance', 'slot']},
 'entity.appearance': {'description': '写主色 #AARRGGBB 和可选百分比透明度 0–100。enable=true 额外写启用位，启用位未经真机验证。',
                       'required': ['entityId', 'color'],
                       'optional': ['opacity', 'enable']},
 'entity.remark': {'description': '编辑实体备注，text=null 删除备注。备注不承担游戏内提示显示。',
                   'required': ['entityId', 'text'],
                   'optional': []},
 'entity.tag': {'description': '添加或移除单位标签引用，action 取 add 或 remove，标签索引须在目标环境存在。',
                'required': ['entityId', 'action', 'tagIndex'],
                'optional': []},
 'entity.socket': {'description': '修改已有挂接点的标识和描述，index 从 0 起。无挂接点时需同时指定 name 和 description。不会创建模型骨骼。',
                   'required': ['entityId', 'nodeId'],
                   'optional': ['index', 'name', 'description']},
 'component.copy': {'description': '从同关另一实体复制指定组件，目标须有对应组件组且未装该组件。支持通用组件组 7 及部分已知属性和外观。',
                    'required': ['entityId', 'fromEntityId', 'group', 'kind'],
                    'optional': []},
 'effect.onCreate': {'description': '实体创建时播放限时特效或挂载循环特效。需已有特效组件和有效挂接点，assetId 请换成对应池的配置 '
                                    'ID。示例编号只说明格式，资源存在性及渲染未验证。offset、rotation 均为三元数组。',
                     'required': ['entityId', 'graphId', 'assetId'],
                     'optional': ['name',
                                  'socket',
                                  'loop',
                                  'followPosition',
                                  'followRotation',
                                  'offset',
                                  'rotation',
                                  'scale',
                                  'sound']},
 'audio.onCreate': {'description': '实体创建时用节点 594 添加音效播放器，目标实体必须已配置音效播放器组件，脚本无法验证该前置。assetIndex '
                                   '为播放器音效资产索引，示例值仅演示格式。3D 衰减方式 attenuation 取 linear、fastThenSlow 或 '
                                   'slowThenFast。',
                    'required': ['entityId', 'graphId', 'assetIndex', 'volume', 'speed'],
                    'optional': ['name',
                                 'loop',
                                 'interval',
                                 'spatial',
                                 'radius',
                                 'attenuation',
                                 'socket',
                                 'offset']},
 'audio.forPlayer': {'description': '玩家事件触发单次 2D 音效，使用节点 598。entityId 为挂图实体，播放目标来自事件。event 可选 '
                                    'allDown、recovered、allRevived、teleported、interaction。示例 assetIndex '
                                    '仅演示格式。',
                     'required': ['entityId', 'graphId', 'assetIndex', 'volume', 'speed', 'event'],
                     'optional': ['name']}}


def _integer(key, value, minimum=1, maximum=4294967295):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{key} 需要 {minimum} 到 {maximum} 之间的整数')
    return value


def _float(key, value, minimum=0, maximum=3.4028234663852886e+38):
    if type(value) not in (int, float) or not minimum <= value <= maximum or (not math.isfinite(value)):
        raise ValueError(f'{key} 的数值超出范围或不是有限数')
    return appearance.as_float32(value)


def _text(key, value):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ValueError(f'{key} 需要非空文本，不能含 NUL 字符')
    return value


def _flag(op, key, default):
    value = op.get(key, default)
    if type(value) is not bool:
        raise ValueError(f'{key} 需要 true 或 false')
    return value


def _vector(key, value):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f'{key} 需要含三个数的数组')
    return {'vector3': [_float(key, v, -3.4028234663852886e+38) for v in value]}


def _has_effect_slots(entity):
    comp = entity.component(7, 18)
    if comp is None:
        return False
    slots = [f for f in comp.raw if f.number == 28 and f.data]
    return len(slots) == 1 and {9, 10} <= {f.number for f in gil.parse_fields(slots[0].data) if f.wire_type == gil.WIRE_LENGTH}


def inspect_entity(record: geometry.EntityRecord) -> dict:
    result = {'components': [[c.group, c.kind] for c in record.components], 'soundIds': [], 'attachmentIds': [], 'hasEffectSlots': False, 'remark': None, 'tagIndices': []}
    raw = record.raw_bytes
    for key, read in (('remark', lambda: remarks._remark_state(raw)['text']), ('tagIndices', lambda: tags._state(raw)['indices']), ('soundIds', lambda: [e['soundId'] for e in sounds._state(raw)['entries']]), ('attachmentIds', lambda: [n['id'] for n in sockets._node_state(raw)['nodes']]), ('hasEffectSlots', lambda: _has_effect_slots(record))):
        try:
            result[key] = read()
        except ValueError as exc:
            result.setdefault('inspectionIssues', {})[key] = str(exc)
    return result


def graph_media(table) -> list[dict]:
    ports = {93: ('timedEffect', 0, 'assetId'), 94: ('loopEffect', 0, 'assetId'), 473: ('loopEffect', 1, 'assetId'), 594: ('audio', 1, 'assetIndex'), 598: ('audio', 1, 'assetIndex')}
    references = []
    for graph in table.records:
        if graph.header.get(2) != 20000:
            continue
        for node in graph.nodes:
            if node.definition_id not in ports:
                continue
            bank, index, field = ports[node.definition_id]
            try:
                value, = (p for p in nodegraph_edges.parse_values(node) if p.port_kind == 3 and p.port_index == index and p.explicit)
            except ValueError:
                continue
            expected = (1, 20, 4294967295) if field == 'assetId' else (2, 3, 2147483647)
            if (value.storage, value.server_param_type) != expected[:2] or type(value.value) is not int or (not 1 <= value.value <= expected[2]):
                continue
            references.append({'graphId': graph.graph_id, 'nodeId': node.index, 'def': node.definition_id, 'bank': bank, field: value.value, 'assetVerified': False})
    return references


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _socket(op, target):
    slot = _text('socket', op.get('socket', 'GI_RootNode'))
    names = [n['id'] for n in sockets._node_state(target.raw_bytes)['nodes']]
    _check(names.count(slot) == 1, f'挂接点 {slot} 不存在或不唯一，可用挂接点 {names}')
    return slot


def _effect(data, op, target):
    _check(_has_effect_slots(target), '未找到目标实体的特效槽。请选择 inspect 中 hasEffectSlots=true 的实体')
    slot = _socket(op, target)
    follow = _flag(op, 'followPosition', True)
    rotate = _flag(op, 'followRotation', follow)
    _check(follow or not rotate, '跟随旋转要求跟随位置')
    asset = _integer('assetId', op['assetId'])
    scale = _float('scale', op.get('scale', 1))
    _check(scale > 0, 'scale 必须大于 0')
    definition = 94 if _flag(op, 'loop', False) else 93
    inputs = {'0': asset, '2': slot, '3': follow, '4': rotate, '5': _vector('offset', op.get('offset', [0, 0, 0])), '6': _vector('rotation', op.get('rotation', [0, 0, 0])), '7': scale, '8': _flag(op, 'sound', True)}
    return _media_graph(data, op, target, 71, definition, inputs, 1, {'assetId': asset})


def _audio(data, op, target):
    asset = _integer('assetIndex', op['assetIndex'], maximum=2147483647)
    speed = _float('speed', op['speed'])
    _check(speed > 0, 'speed 必须大于 0')
    inputs = {'1': asset, '2': _integer('volume', op['volume'], 0, 2147483647), '3': speed}
    if op['op'] == 'audio.forPlayer':
        event = _text('event', op['event'])
        _check(event in PLAYER_EVENTS, f'event 仅支持 {list(PLAYER_EVENTS)}')
        return _media_graph(data, op, target, PLAYER_EVENTS[event], 598, inputs, 0, {'assetIndex': asset})
    loop = _flag(op, 'loop', False)
    spatial = _flag(op, 'spatial', False)
    _check(loop or 'interval' not in op, 'interval 需要 loop=true')
    _check(spatial or not {'radius', 'offset', 'attenuation', 'socket'} & op.keys(), 'radius、offset、attenuation、socket 需要 spatial=true')
    mode = _text('attenuation', op.get('attenuation', 'linear'))
    _check(mode in ATTENUATION, f'attenuation 仅支持 {list(ATTENUATION)}')
    radius = _float('radius', op.get('radius', 0))
    _check(not spatial or radius > 0, '3D 音效需要正数 radius')
    inputs.update({'4': loop, '5': _float('interval', op.get('interval', 0)), '6': spatial, '7': radius, '8': ATTENUATION[mode], '9': _socket(op, target) if spatial else '', '10': _vector('offset', op.get('offset', [0, 0, 0]))})
    return _media_graph(data, op, target, 71, 594, inputs, 0, {'assetIndex': asset, 'requires': '实体已有音效播放器组件', 'playerComponentVerified': False})


def _media_graph(data, op, target, event, definition, inputs, pin, extra):
    import graph_ops
    graph_id = _integer('graphId', op['graphId'])
    name = _text('name', op.get('name', f'媒体事件{graph_id}'))
    graph = {'op': 'graph.create', 'graphId': graph_id, 'name': name, 'nodes': [{'def': event}, {'def': definition, 'inputs': inputs}], 'edges': [{'from': [1, 0], 'to': [2, 0]}, {'kind': 'data', 'from': [1, 0], 'to': [2, pin]}]}
    generated, report = graph_ops.apply(data, graph)
    mounted, mount = graph_ops.apply(generated, {'op': 'graph.mount', 'entityId': target.entity_id, 'graphId': graph_id})
    _check(graph_id in graph_mount.read_state(mounted, target.entity_id)['mounted'], '媒体图挂载读回失败')
    return (mounted, {'graph': report, 'mount': mount, 'event': event, 'definition': definition, **extra, 'assetVerified': False, 'runtimeVerified': False})


def _copy(data, op, records, target):
    group = _integer('group', op['group'], 5, 7)
    kind = _integer('kind', op['kind'])
    if group != 7 and (group, kind) not in {(5, 13), (5, 30), (5, 47), (6, 11), (6, 22)}:
        raise ValueError('可复制通用组件组 7、实体属性 5/13、30、47 和组件 6/11、22')
    source = components._find_unique(records, _integer('fromEntityId', op['fromEntityId']), 'base')
    _check(source.entity_id != target.entity_id, '来源与目标实体重合')
    indices = components.wrapper_indices(source.fields, group, kind)
    _check(len(indices) == 1, '来源实体缺少对应组件或有多个同类组件')
    original = source.fields[indices[0]]
    new, _ = components._append_wrapper(data, target.entity_id, group, kind, original)
    copied = components._find_unique(geometry.read_entity_records_blob(new), target.entity_id, 'result')
    matches = components.wrapper_indices(copied.fields, group, kind)
    _check(len(matches) == 1 and copied.fields[matches[0]] == original, '组件复制读回不一致')
    return (new, {'fromEntityId': source.entity_id, 'entityId': target.entity_id, 'group': group, 'kind': kind, 'wrapperSha256': hashlib.sha256(components.wrapper_bytes(original)).hexdigest(), 'referenceRemapping': False})


def apply(data: bytes, op: dict) -> tuple[bytes, dict]:
    action = op.get('op') if isinstance(op, dict) else None
    if not isinstance(action, str) or action not in OPS:
        raise ValueError('不支持的媒体操作')
    required, optional = (set(OPS[action]['required']), set(OPS[action]['optional']))
    extra = op.keys() - required - optional - {'op'}
    if extra or required - op.keys():
        raise ValueError(f'{action} 缺字段 {sorted(required - op.keys())}，多余字段 {sorted(extra)}')
    eid = _integer('entityId', op['entityId'])
    records = geometry.read_entity_records_blob(data)
    target = components._find_unique(records, eid, 'base')
    if action == 'component.copy':
        return _copy(data, op, records, target)
    if action == 'effect.onCreate':
        return _effect(data, op, target)
    if action in ('audio.onCreate', 'audio.forPlayer'):
        return _audio(data, op, target)

    def edit(writer, rewrite):
        changed, _ = writer._edit_record(data, eid, rewrite)
        decoded = geometry.read_entity_records_blob(changed)
        _check(len(decoded) == len(records), '实体数量发生变化')
        return (changed, components._find_unique(decoded, eid, 'result').raw_bytes)
    if action == 'entity.sound':
        sound_id = _integer('soundId', op['soundId'])
        slot = _integer('slot', op.get('slot', 0), 0)
        distance = _float('distance', op['distance']) if 'distance' in op else None
        if slot and (not target.component(5, 47)):
            raise ValueError('首次设置音效时，slot 只能为 0')
        changed, body = edit(sounds, lambda b: sounds._set_in_body(b, slot, sound_id, distance))
        entries = sounds._state(body)['entries']
        _check(slot < len(entries) and entries[slot]['soundId'] == sound_id, '音效编号读回失败')
        pair = [entries[slot]['floats'].get(str(n)) for n in sounds.ENTRY_DISTANCE_FIELDS]
        _check(distance is None or pair == [distance, distance], '音效距离读回失败')
        state = {'soundId': sound_id, 'slot': slot, 'distancePair': pair, 'observedId': sound_id in SOUND_IDS, 'assetVerified': False}
    elif action == 'entity.appearance':
        text = _text('color', op['color'])
        _check(re.fullmatch('(?:0[xX]|#)?[0-9a-fA-F]{8}', text), '颜色应为 #AARRGGBB')
        color = appearance.parse_color(text)
        opacity = _float('opacity', op['opacity'], 0, 100) if 'opacity' in op else None
        enable = _flag(op, 'enable', False)
        changed, body = edit(appearance, lambda b: appearance._set_in_body(b, color, opacity, enable))
        state = appearance._appearance_state(body)
        _check(state['color'] == color and (opacity is None or state['opacity'] == opacity) and (not enable or state['enabled'] == 1), '外观读回失败')
        state.pop('payloadHex', None)
    elif action == 'entity.remark':
        text = op['text']
        if text is None:
            changed, body = edit(remarks, remarks._clear_in_body)
        else:
            _text('text', text)
            changed, body = edit(remarks, lambda b: remarks._set_in_body(b, text))
        state = remarks._remark_state(body)
        _check(state['text'] == text and state['present'] == (text is not None), '备注读回失败')
        state.pop('payloadHex', None)
    elif action == 'entity.tag':
        index = _integer('tagIndex', op['tagIndex'])
        _check(op['action'] in ('add', 'remove'), 'action 仅支持 add 或 remove')
        add = op['action'] == 'add'
        changed, body = edit(tags, lambda b: tags._set_in_body(b, index, add=add))
        indices = tags._state(body)['indices']
        _check((index in indices) == add, '单位标签读回失败')
        state = {'indices': indices}
    else:
        node_id = _text('nodeId', op['nodeId'])
        index = _integer('index', op.get('index', 0), 0)
        name = _text('name', op['name']) if 'name' in op else None
        desc = _text('description', op['description']) if 'description' in op else None
        old = sockets._node_state(target.raw_bytes)['nodes']
        _check(index < max(1, len(old)), '挂接点序号超出范围')
        _check(len(old) <= 1 or 'index' in op, '存在多个挂接点，请指定 index')
        _check(not any((n['id'] == node_id and n['index'] != index for n in old)), '挂接点重复')
        changed, body = edit(sockets, lambda b: sockets._set_in_body(b, node_id, name, desc, index))
        nodes = sockets._node_state(body)['nodes']
        _check(index < len(nodes) and nodes[index]['id'] == node_id and (name is None or nodes[index]['name'] == name) and (desc is None or nodes[index]['description'] == desc), '挂接点读回失败')
        state = {k: nodes[index][k] for k in ('id', 'name', 'description', 'index')}
    return (changed, {'entityId': eid, **state})
