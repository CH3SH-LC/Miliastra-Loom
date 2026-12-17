from __future__ import annotations
LIMIT = 64


def one(fields, number, wire_type, optional=False):
    found = [f for f in fields if f.number == number]
    if not found and optional:
        return None
    if len(found) != 1 or found[0].wire_type != wire_type:
        raise ValueError(f'DICT_FIELD_INVALID:{number}')
    return found[0]


def msg(fields, number):
    return one(fields, number, 2).children()


def num(fields, number, default=None):
    field = one(fields, number, 0, optional=default is not None)
    return field.value if field else default


def descriptor(fields):
    declared = msg(fields, 4)
    if num(declared, 1) != 1 or any((f.number == 101 for f in declared)):
        raise ValueError('DICT_EXPECT_SERVER_DESCRIPTOR')
    server = msg(declared, 100)
    result = {'serverType': num(server, 1), 'implementation': num(server, 2, 0)}
    binding = one(server, 101, 2, optional=True)
    if binding:
        fields = binding.children()
        result.update(keyServerType=num(fields, 1), valueServerType=num(fields, 2))
        result['bindingExtras'] = [{'field': f.number, 'wire': f.wire_type, 'value': f.value, 'hex': (f.data or b'').hex()} for f in fields if f.number not in (1, 2)]
    result['schemaFields'] = [f.number for f in server if f.number >= 100]
    return result


def typed(fields, branch):
    if any((f.number not in (1, 2, 4, 5, branch) for f in fields)):
        raise ValueError('DICT_TYPED_VALUE_UNKNOWN_FIELD')
    if [f.number for f in fields if 101 <= f.number <= 112] != [branch]:
        raise ValueError('DICT_STORAGE_ONEOF')
    return ({'storageKind': num(fields, 1), 'isValueSet': num(fields, 2, 0), **descriptor(fields)}, msg(fields, branch))


def leaf(fields):
    storage = num(fields, 1)
    branches = {1: 101, 2: 102}
    if storage not in branches:
        return {'storageKind': storage, 'isValueSet': num(fields, 2, 0), **descriptor(fields), 'unsupportedLeaf': True}
    result, payload = typed(fields, branches[storage])
    if any((f.number != 1 for f in payload)):
        raise ValueError('DICT_SCALAR_UNKNOWN_FIELD')
    scalar = one(payload, 1, 0, optional=True)
    value = scalar.value if scalar else 0
    if storage == 2:
        if value >= 1 << 63:
            value -= 1 << 64
        if not -(1 << 31) <= value < 1 << 31:
            raise ValueError('DICT_INT32_RANGE')
    elif not 0 <= value < 1 << 32:
        raise ValueError('DICT_UINT32_RANGE')
    result.update(scalarPresent=scalar is not None, tagged={'uint' if storage == 1 else 'int': value})
    return result


def read_dictionary(fields):
    result, payload = typed(fields, 112)
    if result['storageKind'] != 10003:
        raise ValueError('DICT_EXPECT_STORAGE_10003')
    if any((f.number != 1 or f.wire_type != 2 for f in payload)):
        raise ValueError('DICT_MAP_STORAGE_SHAPE')
    pairs = []
    for field in payload:
        entry, pair = typed(field.children(), 111)
        if any((f.number not in (1, 2) for f in pair)):
            raise ValueError('DICT_PAIR_STORAGE_SHAPE')
        entry.update(key=leaf(msg(pair, 1)), value=leaf(msg(pair, 2)))
        pairs.append(entry)
    result['pairs'] = pairs
    return result


def integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('DICT_EXPECTATION_INTEGER:' + label)
    return value
