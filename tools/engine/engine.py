from __future__ import annotations
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
import entity_create_from_template as creation
import entity_geometry as geometry
import gil_container as gil
import graph_mount
import level_skeleton as skeleton
import nodegraph_edit as graphs
import terrain
MODULES = ('option_ops',
 'environment_ops',
 'npc_ops',
 'world_ops',
 'graph_ops',
 'media_ops',
 'system_ops',
 'shop_ops',
 'launch_ops',
 'skill_ops',
 'action_ops',
 'hit_ops',
 'summon_ops',
 'path_ops',
 'record_ops',
 'attachment_ops',
 'projectile_ops',
 'persistence_ops',
 'status_ops',
 'library_ops',
 'follow_ops',
 'inventory_ops',
 'actor_ops',
 'ability_ops',
 'panel_ops',
 'slot_ops',
 'career_ops',
 'faction_ops',
 'combat_ops',
 'camera_ops',
 'logic_ops',
 'higher',
 'preset_ops',
 'follower_public',
 'ui_assets_public',
 'donor_public',
 'extra_public')
MAX_SPEC = 16 * 1024 * 1024


class EngineError(ValueError):

    def __init__(self, code, detail, **context):
        super().__init__(str(detail))
        self.info = {'error': code, 'detail': str(detail), **context}


def _module(name):
    module = importlib.import_module(name)
    if Path(module.__file__).resolve() != HERE / (name + '.py'):
        raise EngineError('MODULE_CONFLICT', name)
    return module


def operations():
    specs, writers = ({}, {})
    for name in MODULES:
        module = _module(name)
        for action, spec in module.OPS.items():
            if action in specs:
                raise EngineError('DUPLICATE_OPERATION', action)
            specs[action] = spec
            writers[action] = module.apply
    return (specs, writers)


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _relative(path):
    return path.relative_to(ROOT).as_posix()


def project_path(value, suffix, output=False):
    if type(value) is not str or not value.startswith('workspace/') or any((x in value for x in ('\\', ':', '\x00'))):
        raise EngineError('INVALID_PATH', '只允许 workspace/ 下的工作副本')
    here = ROOT
    for part in value.split('/'):
        if not part or part in ('.', '..') or part.endswith(('.', ' ')):
            raise EngineError('INVALID_PATH', '路径包含无效组件')
        here = here / part
        if here.is_symlink() or getattr(here, 'is_junction', lambda: False)() or here.resolve() != here:
            raise EngineError('INVALID_PATH', '不支持链接路径')
    if here.suffix.lower() != suffix or (output and here.exists()) or (not output and (not here.is_file())):
        raise EngineError('INVALID_PATH', '检查扩展名、输入文件和目标文件是否已存在')
    return here


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EngineError('DUPLICATE_KEY', key)
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise EngineError('INVALID_NUMBER', value)
    return number


def load_spec(value=None, inline=None):
    if inline is not None:
        raw = inline.encode('utf-8')
    elif value == '-':
        raw = sys.stdin.buffer.read(MAX_SPEC + 1)
    else:
        with project_path(value, '.json').open('rb') as stream:
            raw = stream.read(MAX_SPEC + 1)
    if len(raw) > MAX_SPEC:
        raise EngineError('SPEC_TOO_LARGE', '单个关卡描述限 16 MiB。')
    spec = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_object, parse_float=_finite, parse_constant=_finite)
    if not isinstance(spec, dict) or not {'base', 'steps'} <= spec.keys():
        raise EngineError('INVALID_SPEC', '需要 JSON 对象，包含 base 及非空 steps 数组。')
    extra = spec.keys() - {'base', 'baseSha256', 'profile', 'steps'}
    if extra:
        raise EngineError('UNEXPECTED_FIELDS', sorted(extra))
    if not isinstance(spec['steps'], list) or not spec['steps']:
        raise EngineError('INVALID_STEPS', 'steps 必须是非空数组。')
    return spec


def _profile(value):
    if value is not None:
        raise ValueError('此版本只支持单份关卡副本')
    return (None, None)


def _read(blob):
    container = gil.decode_container(blob)
    if container.subtype != gil.SUBTYPE_LEVEL:
        raise EngineError('NOT_LEVEL', '输入不是 .gil 关卡。')
    level = gil.parse_level(container.payload)
    entities = geometry.read_entity_records_blob(blob)
    table, _, exact = graphs.read_level_table(blob)
    if not exact:
        raise EngineError('NON_CANONICAL_GIL', '关卡无法逐字节解码后重编码。')
    for kind, ids in (('entity', [e.entity_id for e in entities]), ('graph', table.graph_ids)):
        if None in ids or len(set(ids)) != len(ids):
            raise EngineError('INVALID_IDS', f'{kind} 标识缺失或重复。')
    return (level, entities, table)


def _mounts(entity):
    wrappers = graph_mount._kind3_wrappers(entity.fields)
    if len(wrappers) != 1 or graph_mount._payload_field(wrappers[0][1]) is None:
        return None
    return graph_mount._mounted(wrappers[0][1])


def _mount_budget(level):
    hosts = []
    for root, field, label in [(4, 7, '元件'), (5, 6, '实体')]:
        for table in gil._all(level.raw, root):
            for row in gil._all(table.children(), 1):
                body = row.children()
                count = 0
                for part in gil._all(body, field):
                    tags = part.children()
                    kind = gil._first(tags, 1)
                    if kind is not None and kind.value == 3:
                        count += len(graph_mount._mounted(tags))
                if count:
                    hosts.append({'hostKind': label, 'id': gil._first(body, 1).value, 'graphs': count})
    return {'perHostLimit': 10, 'hosts': hosts, 'overLimit': [h for h in hosts if h['graphs'] > 10]}


def _check_mount_budget(level):
    budget = _mount_budget(level)
    if budget['overLimit']:
        names = '、'.join((f"{h['hostKind']} {h['id']} 有 {h['graphs']} 张" for h in budget['overLimit']))
        raise EngineError('HOST_GRAPH_LIMIT', f'{names}。超限模式每个元件或实体最多挂 10 张节点图。', overLimit=budget['overLimit'])
    return budget


def _entity_info(entity):
    template = entity.tag if entity.ref.get(2) == 1 and entity.ref.get(1) == entity.tag else None
    mounts = _mounts(entity)
    result = {'entityId': entity.entity_id, 'name': creation.read_name(entity), 'templateId': template, 'hasGraphSlot': mounts is not None, 'graphIds': mounts or []}
    if entity.tag and entity.ref.keys() == {1} and (1077936128 < entity.ref[1] < 1082130432):
        result.update(libraryObjectId=entity.ref[1], modelId=entity.tag)
    if entity.transform:
        result['position'] = entity.transform.position.triple()
        result['rotation'] = entity.transform.rotation.triple()
        result['scale'] = entity.transform.scale.triple()
    result.update(_module('media_ops').inspect_entity(entity))
    result.update(_module('world_ops').inspect_object(entity))
    result.update(_module('option_ops').inspect_options(entity))
    result.update(_module('launch_ops').inspect_launcher(entity))
    result.update(_module('shop_ops').inspect_shop(entity))
    result.update(_module('ability_ops').inspect_entity(entity))
    result.update(_module('follow_ops').inspect_follower(entity))
    result['variables'] = _module('variable_ops').inspect_entity(entity)
    return result


def _summary(report):
    return {key: report[key] for key in ('verdict', 'mode', 'modeVerdict', 'knownGaps', 'missing', 'fields', 'entities', 'graphs', 'refsConsistent', 'hasTerrain')}
_OUTPUTS = {'path.create': 'path', 'status.createBlank': 'status', 'status.createTimed': 'status', 'library.object': 'library', 'library.deploy': 'entity', **{op: 'entity' for op in ('entity.place', 'entity.copy')}, **{op: 'graph' for op in ('graph.create', 'logic.when', 'character.when', 'audio.onCreate', 'audio.forPlayer', 'effect.onCreate')}, **{op: 'ui' for op in ('ui.clone', 'ui.text.create', 'ui.progress.create', 'ui.interaction.create')}, 'template.clone': 'template', 'template.material': 'template', 'template.valuedItem': 'template', 'skill.createBlank': 'template', 'skill.clone': 'template', 'skill.recoverDraft': 'template', 'template.currency': 'template', 'template.customShop': 'template', 'camera.clone': 'camera'}
_ID_KEYS = {'entityId': 'entity',
 'prototype': 'entity',
 'fromEntityId': 'entity',
 'source': 'entity',
 'graphId': 'graph',
 'guid': 'ui',
 'parentGuid': 'ui',
 'sourceGuid': 'ui',
 'sourceId': 'template',
 'shopId': 'template',
 'careerId': 'template'}


def _suggest(kind, data, level, entities, table, registered, count=1):
    if type(count) is not int or not 1 <= count <= 3000:
        raise EngineError('INVALID_COUNT', '阵列需要 1 至 3000 个位置。')
    if kind == 'entity':
        low, high = (1077936129, 1082130431)
        records = (e.entity_id for e in entities)
    elif kind == 'ui':
        low, high = (1073741825, 1077936127)
        records = _module('ui_ops').ui_guids(data)
    else:
        low, high = (1073741825, 1077936127)
        records = (g.graph_id for g in table.records if g.header.get(2) == 20000)
    start = max((x for x in records if low <= x <= high), default=low - 1) + 1
    used = {level.level_id, *table.graph_ids, *(registered or ()), *(e.entity_id for e in entities)}
    if kind == 'graph':
        compiler = _module('graph_ops')._compiler()
    for begin, end in ((start, high + 1), (low, start)):
        run = 0
        for candidate in range(begin, end):
            if candidate in used or gil.write_varint(candidate) in data:
                run = 0
            else:
                run += 1
                if run == count:
                    return candidate - run + 1
    return None


def _lookup(value, kind, bindings, entities):
    if set(value) == {'select'} and kind == 'entity':
        match = value['select']
        if not isinstance(match, dict) or not match or match.keys() - {'name', 'templateId'} or ('name' in match and (not isinstance(match['name'], str) or not match['name'].strip())) or ('templateId' in match and type(match['templateId']) is not int):
            raise EngineError('INVALID_SELECTOR', 'select 需要 name 或整数 templateId。')
        hits = [e.entity_id for e in entities if ('name' not in match or creation.read_name(e) == match['name']) and ('templateId' not in match or (e.ref.get(2) == 1 and e.ref.get(1) == e.tag == match['templateId']))]
        if len(hits) != 1:
            raise EngineError('ENTITY_SELECTION', f'{match} 匹配 {len(hits)} 个实体，需要唯一匹配。')
        return hits[0]
    name = value.get('ref')
    if value.keys() - {'ref', 'index'} or not isinstance(name, str) or name not in bindings:
        raise EngineError('UNKNOWN_REFERENCE', f'{value} 需要引用前面步骤的 as 名称。')
    target = bindings[name]
    if target['kind'] != kind:
        raise EngineError('REFERENCE_KIND', f"{name} 是 {target['kind']}，此处需要 {kind}。")
    index = value.get('index', 0)
    if type(index) is not int or not 0 <= index < len(target['ids']):
        raise EngineError('REFERENCE_INDEX', f"{name} 的 index 应在 0 和 {len(target['ids']) - 1} 之间。")
    if target['ids'][index] is None:
        raise EngineError('DELETED_REFERENCE', f'{name} 的第 {index} 号物件已移除。')
    return target['ids'][index]


def _resolve_step(step, bindings, data, level, entities, table, registered):
    op = dict(step)
    action = op['op']
    kind = _OUTPUTS.get(action)
    if 'as' in op:
        alias = op.pop('as')
        if not kind or not isinstance(alias, str) or (not alias) or (alias.strip() != alias) or (alias in bindings):
            raise EngineError('INVALID_BINDING', 'as 仅用于创建步骤，名称不能为空、重复或有首尾空格。')
    keys = _ID_KEYS.copy()
    if action.startswith('entity.'):
        keys['id'] = 'entity'
    elif action == 'library.deploy':
        keys['source'] = 'library'
    elif action == 'path.update':
        keys['id'] = 'path'
    elif action == 'status.rename':
        keys['id'] = 'status'
    elif action == 'library.rename':
        keys['id'] = 'library'
    elif action in ('camera.update', 'camera.clone'):
        keys['id'] = keys['sourceId'] = 'camera'
    elif action in ('combat.stats', 'skill.rename', 'template.rename', 'environment.bake'):
        keys['id'] = 'template'
    for key, expected in keys.items():
        if isinstance(op.get(key), dict):
            op[key] = _lookup(op[key], expected, bindings, entities)
    if kind == 'ui' and 'guid' not in op:
        op['guid'] = _suggest(kind, data, level, entities, table, registered)
        if op['guid'] is None:
            raise EngineError('AUTO_ID_UNAVAILABLE', '无法为控件分配编号。')
    if kind in ('entity', 'graph'):
        field = 'id' if kind == 'entity' else 'graphId'
        if op.get(field) == 'auto':
            if kind == 'graph' and op.get('graphKind', 20000) != 20000:
                raise EngineError('AUTO_ID_UNAVAILABLE', '仅 20000 实体图可自动编号。')
            count = len(op['positions']) if isinstance(op.get('positions'), list) else op.get('repeat', 1)
            op[field] = _suggest(kind, data, level, entities, table, registered, count)
            if op[field] is None:
                raise EngineError('AUTO_ID_UNAVAILABLE', f'无法为 {action} 分配连续编号。')
    return op


def _bind(step, readback, bindings):
    if step['op'] == 'entity.delete':
        for binding in bindings.values():
            if binding['kind'] == 'entity':
                binding['ids'] = [None if i == readback['removed'] else i for i in binding['ids']]
    if 'as' not in step:
        return
    kind = _OUTPUTS[step['op']]
    if kind == 'entity':
        ids = [step['id']] if step['op'] == 'library.deploy' else readback['ids']
    elif kind == 'graph':
        ids = [readback.get('graph', readback)['graphId']]
    else:
        ids = [readback['guid' if kind == 'ui' else 'id']]
    if not ids or any((type(i) is not int or i <= 0 for i in ids)):
        raise EngineError('INVALID_READBACK', step['op'])
    bindings[step['as']] = {'kind': kind, 'ids': list(ids)}


def _terrain_info(index, item):
    bounds = item.bounds
    if bounds:
        z1, x1, z2, x2 = bounds
        bounds = [x1, z1, x2, z2]
    return {'terrain': index, 'terrainId': item.terrain_id, 'name': item.name, 'bounds': bounds, 'transform': item.transform, 'cells': len(item.cells)}


def inspect_level(value, profile=None, offset=0, limit=50):
    if not (0 <= offset and 1 <= limit <= 1000):
        raise EngineError('INVALID_PAGE', 'offset ≥ 0，1 ≤ limit ≤ 1000。')
    path = project_path(value, '.gil')
    registered, profile_info = _profile(profile)
    data = path.read_bytes()
    level, entities, table = _read(data)
    report = _report(path, path, registered)
    if data != path.read_bytes():
        raise EngineError('INPUT_CHANGED', _relative(path))
    page = slice(offset, offset + limit)
    view = {'base': _relative(path), 'baseSha256': _sha(data), 'bytes': len(data), 'profile': profile_info, 'levelId': level.level_id, 'name': level.name, 'mode': report['mode'], 'skeleton': _summary(report), 'localDangling': report['refs']['localDangling'], 'crossLevel': report['refs']['crossLevel'], 'page': {'offset': offset, 'limit': limit}, 'entities': [_entity_info(e) for e in entities[page]], 'graphs': [{'graphId': g.graph_id, 'graphKind': g.header.get(2), 'name': g.name, 'nodes': g.node_count} for g in table.records[page]], 'terrain': []}
    if report['hasTerrain']:
        view['terrain'] = [_terrain_info(i, t) for i, t in enumerate(terrain.terrain_fields_of(level).terrains)]
    if report['mode'] == 'beyond':
        view['graphBudget'] = _mount_budget(level)
    world = _module('world_ops')
    view['localTemplateIds'] = world.available_templates(data, local_only=True)
    view['availableTemplateIds'] = world.available_templates(data)
    view['mediaReferences'] = _module('media_ops').graph_media(table)
    view['signals'] = _module('graph_ops').inspect_signals(data)
    view['interactionButtons'] = _module('combat_ops').inspect(data)
    view['nativeSkills'] = _module('skill_ops').inspect(data)
    view.update(_module('career_ops').inspect(data))
    view['groundSkills'] = _module('slot_ops').inspect(data)
    view['indexedTexts'] = _module('panel_ops').inspect(data)
    view['nativeAbilities'] = _module('ability_ops').inspect(data)
    view['followerSources'] = sorted(_module('follower_public').candidates(entities))
    view['prototypes'] = _module('donor_public').inspect(data)
    view['nativeInventory'] = _module('inventory_ops').inspect(data)
    view['objectLibrary'] = _module('library_ops').inspect(data)
    view['managedPaths'] = _module('path_ops').inspect(data)
    view['recordNames'] = _module('record_ops').inspect(data)
    view['nativeProjectiles'] = _module('projectile_ops').inspect(data)
    view['nativeEquipment'] = _module('equipment_ops').inspect_optional(data)
    view['nativeAchievements'] = _module('persistence_ops').inspect(data)
    view['nativeStatuses'] = _module('status_ops').inspect(data)
    view['nativeActions'] = _module('action_ops').inspect(data)
    view['nativeHitGraphs'] = _module('hit_ops').inspect(data)
    view['nativeNotifyGraphs'] = _module('hit_ops').inspect_notify(data)
    view['nativeSummonGraphs'] = _module('summon_ops').inspect(data)
    view['combatBindings'] = _combat_bindings(view)
    view['startingCurrency'] = _module('shop_ops').inspect_start_currency(data)
    view['nativeCreatures'] = _module('creature_ops').inspect(data)
    view['sceneCreatures'] = _module('creature_ops').inspect_scene(data)
    view['creatureWarnings'] = []
    if view['nativeCreatures'] and (not view['sceneCreatures']):
        view['creatureWarnings'].append('仅识别到元件编辑区造物预览，未识别到已登记的场景造物。请检查 creature.deploy。')
    by_id = {a['id']: a for a in _module('faction_ops').inspect(data)}
    for creature in view['nativeCreatures']:
        creature.update(table=8, group=400)
        creature.update(by_id.get(creature['id'], {}))
        creature.update(_module('shop_ops').inspect_merchant(data, creature['id']))
    view['cameras'] = _module('camera_ops').inspect(data)
    view.update(_module('system_ops').inspect(data))
    view['spatialReview'] = _module('spatial_review').review(view)
    view['nextEntityId'] = _suggest('entity', data, level, entities, table, registered)
    view['nextGraphId'] = _suggest('graph', data, level, entities, table, registered)
    view['idScope'] = '仅为本副本的物件和 20000 图候选值，未向编辑器保留。新建时可传 auto。'
    if not registered and view['localDangling']:
        view['hint'] = '检测到悬空引用，请先核实跨关依赖。'
    return view


def _combat_bindings(view):
    result = []
    for player in view['playerPresets']:
        career = player.get('careerId')
        rows = [c for c in view['groundSkills'] if c.get('careerId') == career]
        slots = rows[0] if len(rows) == 1 else {}
        for role in ('attack', 'skill1', 'skill2') if slots.get('skill2Id') else ('attack', 'skill1'):
            skill_id = slots.get(role + 'Id')
            if not skill_id and len(rows) == 1 and (not slots.get('unsupportedShape')):
                continue
            entry = dict(playerTemplateId=player['playerTemplateId'], careerId=career, slot=role, skillId=skill_id, runtimeVerified=False)
            result.append(entry)
            if not skill_id:
                entry['status'] = 'unresolvedCareer'
                continue
            if player['differingInstances']:
                entry['status'] = 'differentPlayerInstances'
                continue
            if not slots.get(role + 'MatchingPair'):
                entry['status'] = 'unresolvedSkill'
                continue
            if slots.get(role + 'BlankTimeline'):
                entry['status'] = 'blankTimeline'
                continue
            actions = [a for a in view['nativeActions'] if a['id'] == skill_id]
            if len(actions) != 1 or not actions[0].get('linked'):
                entry['status'] = 'unresolvedAction'
                continue
            action = actions[0]
            entry.update({k: action[k] for k in ('animationId', 'hitMs', 'cooldownSeconds', 'graphId')})
            if not action['graphFound']:
                entry['status'] = 'missingSkillGraph'
                continue
            hits = [h for h in view['nativeHitGraphs'] if h['graphId'] == action['graphId']]
            if not hits:
                messages = [n for n in view.get('nativeNotifyGraphs', ()) if n['graphId'] == action['graphId']]
                if len(messages) == 1:
                    message = messages[0]
                    entry.update({key: message[key] for key in ('signal', 'hasHitbox', 'serverEvent', 'relayGraphId', 'projectileId') if key in message})
                    found = [v for v in view.get('nativeProjectiles', ()) if v.get('id') == message.get('projectileId') and v.get('contactEvent') == 253]
                    match = message.get('careerId') == career and len(found) == 1
                    entry.update(effectType='projectileCue', relayLinked=match, status='linked' if match else 'unresolvedNotifyRelay')
                    continue
                cues = [c for c in view.get('nativeSummonGraphs', ()) if c['graphId'] == action['graphId']]
                if len(cues) == 1:
                    entry.update({k: cues[0][k] for k in ('shape', 'radius', 'damage', 'effect', 'signal')})
                    entry.update({k: cues[0][k] for k in ('relayLinked', 'relayGraphId', 'limit', 'template') if k in cues[0]})
                    entry.update(status='linked' if entry.get('relayLinked') else 'missingSummonRelay', effectType='summonCue')
                    continue
            if len(hits) != 1:
                entry['status'] = 'unrecognizedHitGraph'
                continue
            entry.update({k: hits[0][k] for k in ('shape', 'radius', 'damage', 'effect')})
            entry['status'] = 'linked'
    return result


def _report(path, baseline, registered):
    return skeleton.check(path, registered_ids=registered, baseline_path=baseline)


def _check(path, baseline, registered):
    report = _report(path, baseline, registered)
    if skeleton.exit_code_for(report):
        hint = ''
        if registered is None and report['refs']['localDangling']:
            hint = ' 请检查跨关依赖。'
        raise EngineError('INVALID_SKELETON', report['verdict'] + hint)
    return report


def _field_changes(before, after):

    def group(level):
        grouped = {}
        for field in level.raw:
            grouped.setdefault(field.number, []).append(gil.encode_fields([field]))
        return grouped
    old, new = (group(before), group(after))
    return sorted((k for k in old.keys() | new.keys() if old.get(k) != new.get(k)))


def _publish(staged, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    project_path(_relative(out), '.gil', output=True)
    try:
        if os.name == 'nt':
            os.rename(staged, out)
        else:
            os.link(staged, out)
    except FileExistsError as exc:
        raise EngineError('OUTPUT_EXISTS', _relative(out)) from exc


def compile_level(spec, output=None):
    base = project_path(spec['base'], '.gil')
    out = project_path(output, '.gil', output=True) if output is not None else None
    registered, profile = _profile(spec.get('profile'))
    _, writers = operations()
    original = base.read_bytes()
    initial_sha = _sha(original)
    if 'baseSha256' in spec and str(spec['baseSha256']).lower() != initial_sha:
        raise EngineError('BASE_SHA_MISMATCH', '请重新 inspect 基准副本后更新关卡描述。')
    level, entities, table = _read(original)
    data, receipt, bindings = (original, [], {})
    runtime = project_path('workspace/.scratch/_stage.gil', '.gil', output=True).parent
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime) as folder:
        baseline = Path(folder) / 'base.gil'
        staged = Path(folder) / 'output.gil'
        baseline.write_bytes(original)
        report = _check(baseline, baseline, registered)
        for index, step in enumerate(spec['steps'], 1):
            action = step.get('op') if isinstance(step, dict) else None
            if not isinstance(action, str) or action not in writers:
                raise EngineError('UNKNOWN_OPERATION', '使用 list 查询操作。', step=index, op=action)
            try:
                op = _resolve_step(step, bindings, data, level, entities, table, registered)
                changed, readback = writers[action](data, op)
                if type(changed) is not bytes or not isinstance(readback, dict) or readback.get('ok') is False:
                    raise EngineError('INVALID_READBACK', action)
                current, entities, current_table = _read(changed)
                fields = _field_changes(level, current)
                if 1 in fields or 42 in fields:
                    raise EngineError('IDENTITY_OR_MODE_CHANGED', fields)
                conflicts = set(current_table.graph_ids) - set(table.graph_ids) & (registered or set())
                if conflicts:
                    raise EngineError('GRAPH_LEVEL_CONFLICT', sorted(conflicts))
                staged.write_bytes(changed)
                report = _check(staged, baseline, registered)
                if staged.read_bytes() != changed:
                    raise EngineError('DISK_READBACK_MISMATCH', action)
                _bind(step, readback, bindings)
                receipt.append({'step': index, 'op': action, 'changedFields': fields, 'sha256': _sha(changed), 'readback': readback})
                data, level, table = (changed, current, current_table)
            except Exception as exc:
                code = exc.info['error'] if isinstance(exc, EngineError) else 'STEP_FAILED'
                raise EngineError(code, str(exc), op=action, step=index) from exc
        if data == original:
            raise EngineError('NO_CHANGES', '操作未产生存档字节变化。')
        if base.read_bytes() != original or (profile and _sha((ROOT / profile['path']).read_bytes()) != profile['sha256']):
            raise EngineError('INPUT_CHANGED', '编译期间输入文件已变化，请重新 inspect。')
        result = {'mode': 'build' if out else 'validate', 'base': _relative(base), 'baseSha256': initial_sha, 'profile': profile, 'levelId': level.level_id, 'output': _relative(out) if out else None, 'sha256': _sha(data), 'bytes': len(data), 'skeleton': _summary(report), 'steps': receipt, 'bindings': bindings}
        if report['mode'] == 'beyond':
            result['graphBudget'] = _check_mount_budget(level)
            result['playtestAdvisories'] = _module('playtest_review').advise(spec['steps'])
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if out:
            for step in spec['steps']:
                if step['op'] == 'skill.recoverDraft':
                    _module('preset_ops')._checked_source(step)
            _publish(staged, out)
            if out.read_bytes() != data:
                raise EngineError('PUBLISHED_READBACK_MISMATCH', _relative(out))
        return result
