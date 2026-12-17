from __future__ import annotations
from pathlib import Path
import gil_container as g
import entity_edit as ee
import nodegraph_edit as nge
import level_settings as ls
REQUIRED = {4: '模板表', 6: '页签目录', 9: '界面与引用', 11: '关卡设置', 14: '字典', 42: '模式标志'}
SKELETON_MIN_FIELDS = 44
MODE_CLASSIC = 'classic'
MODE_BEYOND = 'beyond'
BEYOND_KNOWN_GAP = 'missing-f42 (beyond-mode)'
MODE_KNOWN_GAP = 'knownGap: needs-editor-save (f42 absent in 超限)'
MODE_TAMPERED = 'MODE_TAMPERED'


def read_mode_flags(path: Path) -> dict:
    lv = g.read_level(path)
    settings = ls.read_level_settings(path)
    slots = None
    if settings.present and settings.player_slots is not None:
        count = settings.player_slots.count
        slots = count if isinstance(count, int) and (not isinstance(count, bool)) else len(settings.player_slots.indices)
    return {'f42': any((f.number == 42 for f in lv.raw)), 'field11': {'playerSlots': slots, 'factions': len(settings.factions) if settings.present else None}}


def compare_modes(baseline: dict, after: dict) -> str:
    if baseline.get('f42') is False and after.get('f42') is True:
        return '%s: f42 added (baseline 0 -> after 1)' % MODE_TAMPERED
    before11 = baseline.get('field11') or {}
    after11 = after.get('field11') or {}
    for key in ('playerSlots', 'factions'):
        before_value = before11.get(key)
        after_value = after11.get(key)
        if before_value is None or after_value is None:
            continue
        if before_value != after_value:
            return '%s: field11 %s changed (baseline %s -> after %s)' % (MODE_TAMPERED, key, before_value, after_value)
    return MODE_KNOWN_GAP if after.get('f42') is False else 'mode-ok'


def read_graph_record_bytes(path: Path) -> dict[int, bytes]:
    table, _payload, _identical = nge.read_level_table(path.read_bytes())
    return {rec.graph_id: g.encode_fields(rec.raw) for rec in table.records}


def _checked_controls(group: g.Field) -> set[int]:
    source = Path(__file__).resolve().with_name('ui_ops.py')
    import ui_ops
    if Path(ui_ops.__file__).resolve() != source:
        raise ValueError('UI 读取模块路径冲突')
    data = g.encode_container(g.Container(g.SUBTYPE_LEVEL, g.encode_fields([group])))
    controls = ui_ops.ui_guids(data)
    if not controls:
        raise ValueError('控件树结构未知或混有未识别的 502 记录')
    return controls


def check_refs(lv, graph_ids, registered_ids=None, baseline_graph_ids=None, fingerprint_ids=None) -> dict:
    known = set(graph_ids)
    registered = None if registered_ids is None else set(registered_ids)
    ids, refs = ([], [])
    controls, ui_error = (set(), None)
    groups = g._all(lv.raw, 9)
    try:
        if len(groups) > 1:
            raise ValueError('界面与引用字段 9 重复')
        if groups:
            rows = [kid.children() for kid in g._all(groups[0].children(), 502)]
            for row in rows:
                ident, parent = (g._all(row, 501), g._all(row, 504))
                if len(ident) != 1 or len(parent) > 1 or any((f.wire_type != g.WIRE_VARINT for f in ident + parent)):
                    raise ValueError('字段 9/502 标识或父级引用缺失、重复或类型错误')
                ids.append(ident[0].value)
                refs.extend((f.value for f in ident + parent))
            if any((f.number in (502, 505) for row in rows for f in row)):
                controls = _checked_controls(groups[0])
    except ValueError as exc:
        ui_error = str(exc)
    ok, local, cross = ([], [], [])
    for ref in set() if controls else set(refs):
        if ref in known:
            ok.append(ref)
        elif registered is not None and ref in registered:
            cross.append(ref)
        else:
            local.append(ref)
    local = sorted(local)
    cross = sorted(cross)
    ok = sorted(ok)
    foreign_applies = None
    foreign = []
    if registered is not None:
        if baseline_graph_ids is None:
            foreign = sorted(known & registered - {lv.level_id})
        else:
            baseline_set = set(baseline_graph_ids)
            if not baseline_set:
                foreign_applies = True
                foreign = sorted(known & registered - {lv.level_id})
            else:
                foreign_applies = False
            if fingerprint_ids:
                new_ids = known - baseline_set
                foreign = sorted(set(foreign) | new_ids & set(fingerprint_ids))
    return {'field10GraphIds': list(graph_ids), 'field9_502Ids': ids, 'uiControlIds': sorted(controls), 'uiError': ui_error, 'registeredLevelCount': len(registered) if registered is not None else None, 'baselineGraphIds': None if baseline_graph_ids is None else list(baseline_graph_ids), 'okInLevel': ok, 'localDangling': local, 'crossLevel': cross, 'foreignApplies': foreign_applies, 'foreignGraphRecords': foreign, 'dangling': local, 'consistent': not local and (not foreign) and (ui_error is None)}


def check(path: Path, registered_ids=None, baseline_path=None, source_gil=None) -> dict:
    lv = g.read_level(path)
    fields = {f.number for f in lv.raw}
    missing = [{'field': n, 'name': name} for n, name in REQUIRED.items() if n not in fields]
    mode = MODE_CLASSIC if 42 in fields else MODE_BEYOND
    missing_excluding_42 = [m for m in missing if m['field'] != 42]
    effective_missing = missing if mode == MODE_CLASSIC else missing_excluding_42
    min_fields = SKELETON_MIN_FIELDS if mode == MODE_CLASSIC else SKELETON_MIN_FIELDS - 1
    known_gaps = [BEYOND_KNOWN_GAP] if mode == MODE_BEYOND else []
    skeleton_complete = not effective_missing and len(fields) >= min_fields
    ents = []
    try:
        ents = [r.entity_id for r in ee.eg.read_entity_records_blob(path.read_bytes())]
    except Exception:
        pass
    graph_ids, graph_table, graph_error = ([], None, None)
    if 10 in fields:
        try:
            if len(g._all(lv.raw, 10)) != 1:
                raise ValueError('字段 10 重复')
            graph_table = nge.parse_graph_table(lv.raw)
            graph_ids = graph_table.graph_ids
            if getattr(graph_table, 'warnings', None):
                raise ValueError(', '.join(graph_table.warnings))
            if len(set(graph_ids)) != len(graph_ids):
                raise ValueError('图 ID 重复')
        except ValueError as exc:
            graph_error = str(exc)
    mode_flags = read_mode_flags(path)
    baseline_mode = None
    baseline_graph_ids = None
    mode_verdict = MODE_KNOWN_GAP if not mode_flags['f42'] else 'mode-ok'
    fingerprint_ids: set[int] = set()
    if baseline_path is not None:
        baseline_mode = read_mode_flags(baseline_path)
        btable, _bp, _bok = nge.read_level_table(baseline_path.read_bytes())
        baseline_graph_ids = [r.graph_id for r in btable.records]
        mode_verdict = compare_modes(baseline_mode, mode_flags)
        if source_gil is not None and graph_table is not None:
            source_records = read_graph_record_bytes(source_gil)
            baseline_set = set(baseline_graph_ids)
            for rec in graph_table.records:
                if rec.graph_id in baseline_set:
                    continue
                if source_records.get(rec.graph_id) == g.encode_fields(rec.raw):
                    fingerprint_ids.add(rec.graph_id)
    refs = check_refs(lv, graph_ids, registered_ids, baseline_graph_ids, fingerprint_ids)
    refs['graphError'] = graph_error
    if graph_error is not None:
        refs['consistent'] = False
    res = {'path': path.as_posix(), 'bytes': path.stat().st_size, 'fields': len(fields), 'fieldSet': sorted(fields), 'mode': mode, 'missing': missing, 'missingExcluding42': missing_excluding_42, 'knownGaps': known_gaps, 'skeletonComplete': skeleton_complete, 'hasTerrain': 7 in fields, 'entities': len(ents), 'graphs': len(graph_ids), 'modeFlags': mode_flags, 'baselineMode': baseline_mode, 'modeVerdict': mode_verdict, 'refs': refs, 'refsConsistent': refs['consistent']}
    if not res['skeletonComplete']:
        res['verdict'] = 'skeleton-incomplete: ' + ', '.join(('%d(%s)' % (m['field'], m['name']) for m in effective_missing)) if effective_missing else 'skeleton-incomplete: fields=%d' % len(fields)
    elif refs['uiError']:
        res['verdict'] = 'invalid-ui-or-reference: ' + refs['uiError']
    elif refs['graphError']:
        res['verdict'] = 'invalid-graph-table: ' + refs['graphError']
    elif refs['localDangling']:
        res['verdict'] = 'refs-dangling: field9 502 -> ' + ', '.join((str(v) for v in refs['localDangling']))
    elif refs['foreignGraphRecords']:
        res['verdict'] = 'refs-foreign-graph-records: field10 -> ' + ', '.join((str(v) for v in refs['foreignGraphRecords']))
    elif mode == MODE_BEYOND:
        res['verdict'] = 'skeleton-complete-beyond-mode'
    elif refs['crossLevel']:
        res['verdict'] = 'skeleton-complete-cross-level: field9 502 -> ' + ', '.join((str(v) for v in refs['crossLevel']))
    else:
        res['verdict'] = 'skeleton-complete'
    if mode_verdict.startswith(MODE_TAMPERED):
        res['verdict'] = mode_verdict
    return res


def exit_code_for(res: dict) -> int:
    if res['modeVerdict'].startswith(MODE_TAMPERED):
        return 3
    if not res['skeletonComplete']:
        return 2
    return 0 if res['refsConsistent'] else 3
