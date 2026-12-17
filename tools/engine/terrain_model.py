from __future__ import annotations
import hashlib
from gil_container import decode_container, parse_fields, encode_fields
MAX_CELLS = 65536
MAX_EDITS = 4096
LIMIT = 9999


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def uint(value, label, maximum=4294967295):
    require(type(value) is int and 0 <= value <= maximum, f'{label}: expected integer 0..{maximum}')
    return value


def key(x, z):
    return uint(x, 'x', LIMIT - 1) | uint(z, 'z', LIMIT - 1) << 16


def present(row):
    return bool(row[1] or row[3] or row[5])


def canonical(fields):
    return sorted((encode_fields([f]).hex() for f in fields))


def decode_save(blob):
    container = decode_container(blob)
    require(container.subtype == 2, 'NOT_LEVEL_CONTAINER')
    root = parse_fields(container.payload)
    f7 = [f for f in root if f.number == 7]
    require(len(f7) == 1 and f7[0].wire_type == 2, 'ONE_TERRAIN_LIST_REQUIRED')
    children = parse_fields(f7[0].data)
    terrains = []
    for entry in children:
        if entry.number != 1:
            continue
        require(entry.wire_type == 2, 'TERRAIN_ENTRY_WIRE')
        fields = parse_fields(entry.data)
        ids = [f.value for f in fields if f.number == 1 and f.wire_type == 0]
        require(len(ids) == 1, 'ONE_TERRAIN_ID_REQUIRED')
        rows, raw_cells, unknown = ([], {}, [])
        for f in fields:
            if f.number != 4:
                continue
            require(f.wire_type == 2, 'CELL_WIRE')
            parts = parse_fields(f.data)
            values = [0] * 6
            seen = set()
            for part in parts:
                if 1 <= part.number <= 6:
                    require(part.number not in seen and part.wire_type == 0, 'DUPLICATE_OR_INVALID_CELL_FIELD')
                    seen.add(part.number)
                    values[part.number - 1] = uint(part.value, 'cell field')
                else:
                    unknown.append({'key': values[0], 'field': part.number})
            k = values[0]
            require(k not in raw_cells, 'DUPLICATE_CELL_COORDINATE')
            require(k & 65535 < LIMIT and k >> 16 < LIMIT, 'UNSUPPORTED_COORDINATE')
            require(values[1] < LIMIT, 'UNSUPPORTED_HEIGHT_ENCODING')
            require(present(values), 'SERIALIZED_EMPTY_CELL')
            raw_cells[k] = canonical(parts)
            rows.append(values)
        rows.sort()
        require(len(rows) <= MAX_CELLS, 'TERRAIN_CAPTURE_CAPACITY')
        terrains.append({'terrainId': ids[0], 'cells': rows, 'unknownCellFields': unknown, 'rawCells': raw_cells, 'otherFields': canonical([f for f in fields if f.number != 4]), 'raw': encode_fields([entry]).hex()})
    require(len({t['terrainId'] for t in terrains}) == len(terrains), 'DUPLICATE_TERRAIN_ID')
    return {'terrains': terrains, 'otherRoot': {str(n): canonical([f for f in root if f.number == n]) for n in {f.number for f in root} if n != 7}, 'otherTerrainList': canonical([f for f in children if f.number != 1]), 'sha256': digest(blob)}


def select(model, terrain_id):
    found = [t for t in model['terrains'] if t['terrainId'] == terrain_id]
    require(len(found) == 1, 'TERRAIN_ID_NOT_UNIQUE_OR_MISSING')
    return found[0]


def observed_root46_form(encoded_fields):
    if not isinstance(encoded_fields, list) or len(encoded_fields) != 1:
        return False
    try:
        root = parse_fields(bytes.fromhex(encoded_fields[0]))
        if len(root) != 1 or root[0].number != 46 or root[0].wire_type != 2:
            return False
        outer = parse_fields(root[0].data)
        if len(outer) != 1 or outer[0].number != 1 or outer[0].wire_type != 2:
            return False
        inner = parse_fields(outer[0].data)
        return len(inner) == 2 and {f.number for f in inner} == {1, 2} and all((f.wire_type == 0 and type(f.value) is int and (0 <= f.value < 2 ** 64) for f in inner))
    except (ValueError, TypeError):
        return False


def observed_engine_managed_form(encoded_fields, field_number):
    try:
        field_number = int(field_number)
    except (TypeError, ValueError):
        return None
    if not isinstance(encoded_fields, list) or not encoded_fields:
        return None
    if len(encoded_fields) > 8:
        return None
    counts, total = ([], 0)
    for hex_blob in encoded_fields:
        if not isinstance(hex_blob, str):
            return None
        try:
            outer = parse_fields(bytes.fromhex(hex_blob))
        except (ValueError, TypeError):
            return None
        if len(outer) != 1 or outer[0].number != field_number or outer[0].wire_type != 2:
            return None
        try:
            inner = parse_fields(outer[0].data)
        except (ValueError, TypeError):
            return None
        if len(inner) < 20 or len(inner) > 4096:
            return None
        counts.append(len(inner))
        total += len(outer[0].data)
    if total < 512 or total > 1 << 20:
        return None
    if len(counts) == 2 and abs(counts[1] - counts[0]) > 2:
        return None
    return {'rootField': field_number, 'classification': 'engine-managed', 'semanticsVerified': False, 'preservationVerified': False, 'beforeRecordCount': counts[0] if counts else None, 'afterRecordCount': counts[-1] if counts else None, 'reason': 'observed engine/session-managed directory form (>=20 records, bounded size, record delta<=2); semantics unclassified (D-ENV-23)'}


def observed_save_history_form(before_fields, after_fields, field_number=46):
    try:
        field_number = int(field_number)
    except (TypeError, ValueError):
        return None
    if not (isinstance(before_fields, list) and isinstance(after_fields, list) and (len(before_fields) == 1) and (len(after_fields) == 1)):
        return None
    counts, lengths = ([], [])
    for hex_blob in (before_fields[0], after_fields[0]):
        try:
            outer = parse_fields(bytes.fromhex(hex_blob))
        except (ValueError, TypeError):
            return None
        if len(outer) != 1 or outer[0].number != field_number or outer[0].wire_type != 2:
            return None
        try:
            inner = parse_fields(outer[0].data)
        except (ValueError, TypeError):
            return None
        if not inner or any((item.number != 1 or item.wire_type != 2 for item in inner)):
            return None
        counts.append(len(inner))
        lengths.extend((len(item.data) for item in inner))
    before_bytes = len(bytes.fromhex(before_fields[0]))
    after_bytes = len(bytes.fromhex(after_fields[0]))
    if counts[1] != counts[0] + 1 or after_bytes - before_bytes not in (0, 22):
        return None
    return {'rootField': field_number, 'classification': 'engine-managed-history', 'semanticsVerified': False, 'preservationVerified': False, 'beforeRecordCount': counts[0], 'afterRecordCount': counts[1], 'beforeBytes': before_bytes, 'afterBytes': after_bytes, 'recordLengthsEqual': len(set(lengths)) == 1, 'reason': 'observed save-history header form (repeated field1 messages, prepend +1 record, +22 bytes; real D-ENV-23 fixture); semantics unclassified'}


def verify_expected_save(before_blob, after_blob, terrain_id, expected, changed):
    before, after = (decode_save(before_blob), decode_save(after_blob))
    a, b = (select(before, terrain_id), select(after, terrain_id))
    failures = []
    if b['cells'] != expected:
        failures.append('TARGET_CELL_VALUES_DIFFER')
    if a['otherFields'] != b['otherFields']:
        failures.append('TARGET_NAME_OR_TRANSFORM_OR_OTHER_FIELDS_CHANGED')
    if {k: v for k, v in a['rawCells'].items() if k not in changed} != {k: v for k, v in b['rawCells'].items() if k not in changed}:
        failures.append('UNTOUCHED_CELL_FIELDS_CHANGED')
    if {t['terrainId']: t['raw'] for t in before['terrains'] if t['terrainId'] != terrain_id} != {t['terrainId']: t['raw'] for t in after['terrains'] if t['terrainId'] != terrain_id}:
        failures.append('OTHER_TERRAINS_CHANGED')
    root_changes = sorted((n for n in set(before['otherRoot']) | set(after['otherRoot']) if before['otherRoot'].get(n) != after['otherRoot'].get(n)))
    classifications = []
    unknown_changes = []
    for number in root_changes:
        record = {'rootField': int(number), 'beforeBytes': len(before['otherRoot'].get(number) or []) and sum((len(x) // 2 for x in before['otherRoot'].get(number) or [])), 'afterBytes': len(after['otherRoot'].get(number) or []) and sum((len(x) // 2 for x in after['otherRoot'].get(number) or [])), 'beforeSha256': digest(bytes.fromhex(''.join(before['otherRoot'].get(number) or []))), 'afterSha256': digest(bytes.fromhex(''.join(after['otherRoot'].get(number) or []))), 'byteDelta': None, 'classification': 'unknown', 'semanticsVerified': False}
        record['byteDelta'] = (record['afterBytes'] or 0) - (record['beforeBytes'] or 0)
        if number == '40':
            record.update(classification='timestamp', semanticsVerified=True, reason='known save timestamp field 40 (pre-existing allowlist)')
            classifications.append(record)
            continue
        if number == '46':
            history = observed_save_history_form(before['otherRoot'].get('46'), after['otherRoot'].get('46'), 46)
            if history:
                record.update(history)
                classifications.append(record)
                continue
        if number == '46' and all((observed_root46_form(m['otherRoot'].get('46')) for m in (before, after))):
            record.update(classification='engine-managed-opaque', semanticsVerified=False, preservationVerified=False, beforeEncodedFields=before['otherRoot'].get('46'), afterEncodedFields=after['otherRoot'].get('46'), reason='observed native-save opaque value changed (pre-existing classification); semantics remain unclassified')
            classifications.append(record)
            continue
        if number in ('6', '46'):
            engine = observed_engine_managed_form(before['otherRoot'].get(number), number)
            if engine and observed_engine_managed_form(after['otherRoot'].get(number), number):
                record.update(engine)
                classifications.append(record)
                continue
        record['reason'] = 'unclassified root-field change (content domain must be byte-identical)'
        classifications.append(record)
        unknown_changes.append(number)
    if unknown_changes:
        failures.append('UNRELATED_LEVEL_FIELDS_CHANGED')
    if before['otherTerrainList'] != after['otherTerrainList']:
        failures.append('TERRAIN_LIST_OTHER_FIELDS_CHANGED')
    engine_managed = [item['rootField'] for item in classifications if item['classification'].startswith('engine-managed')]
    content_fields_unchanged = not unknown_changes
    semantics_verified = all((item['semanticsVerified'] for item in classifications))
    return {'ok': not failures, 'failures': failures, 'terrainId': terrain_id, 'beforeSha256': digest(before_blob), 'afterSha256': digest(after_blob), 'changedTopLevelFields': root_changes, 'cellCount': len(b['cells']), 'fieldClassifications': classifications, 'engineManagedFields': engine_managed, 'contentDomainsByteIdentical': content_fields_unchanged, 'engineManagedChangesAllowed': bool(engine_managed) and (not unknown_changes), 'unclassifiedSaveDifferences': [c for c in classifications if not c['semanticsVerified'] and c['classification'] in ('unknown', 'engine-managed-opaque')], 'allSaveDomainsVerified': not failures and semantics_verified, 'allOtherSavedFieldsPreserved': not failures and semantics_verified, 'fileContentScope': 'terrain-and-protected-domains', 'timestampField40Allowed': True, 'fileContentVerified': not failures, 'nativeSaveVerified': False, 'persistentSaveVerified': False, 'reopenVerified': False, 'visualRebuildVerified': False, 'called': False, 'outcomeUncertain': False}
