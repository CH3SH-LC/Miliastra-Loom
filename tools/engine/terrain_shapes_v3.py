from __future__ import annotations
import terrain_model as model
DIRECTIONS = {'z+': 0, 'x+': 1, 'z-': 2, 'x-': 3}
TYPES = (1, 2, 3)
require = model.require


def decode_slope(value):
    model.uint(value, 'slope code')
    if value == 0:
        return None
    kind, direction = (value >> 4, value & 15)
    if kind not in TYPES or direction not in DIRECTIONS.values():
        return dict(raw=value, known=False)
    return dict(raw=value, known=True, type=kind, direction=next((k for k, v in DIRECTIONS.items() if v == direction)), uiLabel=None, uiLabelVerified=False)


def encode_slope(value):
    require(type(value) is dict and set(value) == {'type', 'direction'}, 'SLOPE_REQUIRES_NATIVE_TYPE_AND_DIRECTION')
    require(type(value['type']) is int and value['type'] in TYPES, 'SLOPE_TYPE_MUST_BE_NATIVE_1_2_3')
    require(type(value['direction']) is str and value['direction'] in DIRECTIONS, 'SLOPE_DIRECTION_MUST_BE_LOCAL_X_OR_Z_AXIS')
    return value['type'] << 4 | DIRECTIONS[value['direction']]


def apply(before, k, edit, materials):
    require(set(edit) <= {'x', 'z', 'op', 'height', 'material', 'slope', 'path'} and ('slope' in edit or 'path' in edit), 'SURFACE_REQUIRES_SLOPE_OR_PATH_NO_RAW_FIELDS')
    require(before is not None or ('height' in edit and 'material' in edit), 'NEW_SURFACE_REQUIRES_HEIGHT_AND_MATERIAL')
    after = list(before or [k, 0, 0, 0, 0, 0])
    require(after[4] in (0, 1), 'UNKNOWN_EXISTING_PATH_ENCODING')
    require(after[5] == 0 or decode_slope(after[5])['known'], 'UNKNOWN_EXISTING_SLOPE_ENCODING')
    if 'height' in edit:
        after[1] = model.uint(edit['height'], 'height', model.LIMIT - 1)
    if 'material' in edit:
        after[2] = model.uint(edit['material'], 'material')
        require(after[2] in materials, 'SURFACE_MATERIAL_NOT_OBSERVED_OR_CATALOGUED')
    require(after[1] > 0, 'SURFACE_REQUIRES_POSITIVE_BASE_HEIGHT')
    if 'slope' in edit:
        slope = 0 if edit['slope'] is None else encode_slope(edit['slope'])
        if slope != after[5]:
            require(after[3] == 0, 'SLOPE_OPERATION_WOULD_CLEAR_WATER')
            require(after[4] == 0 or edit.get('path') is False, 'SLOPE_OPERATION_REQUIRES_EXPLICIT_PATH_REMOVAL')
            require(edit.get('path') is not True, 'CREATE_PATH_IN_A_SEPARATE_ACCEPTED_CARD_AFTER_SLOPE')
            after[5] = slope
    if 'path' in edit:
        require(type(edit['path']) is bool, 'PATH_MUST_BE_BOOLEAN')
        if edit['path']:
            require(after[3] == 0, 'NATIVE_PATH_CREATE_REJECTS_WATER')
        after[4] = int(edit['path'])
    require(after != before, 'NO_OP_CELL_EDIT')
    return after
