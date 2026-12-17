from __future__ import annotations
from graph_ops import _m, _v, _text, _raw
from combat_vehicle import floating
import gil_container as gil


def status_template(kind, key, name):
    if kind == 'maxHp':
        cap, code = (5, 150001)
        params = [_m(2, _v(1, 4), floating(5, 1000), _m(10))]
    elif kind == 'outline':
        cap, code = (1, 710002)
        params = [_m(2, _v(1, 3), _v(4, 6), _m(10), _m(12), _m(13))]
    elif kind == 'seeThrough':
        cap, code = (1, 760002)
        params = [_m(2, _v(1, 10), _m(10), _m(12), _m(13)), _m(2, _v(1, 3), _v(4, 14), _m(10), _m(12), _m(13))]
    else:
        raise ValueError('未登记的原生模板')
    tags = _raw(2, b''.join((gil.write_varint(i) for i in (1404, 1405, 1402))))
    rules = _m(1, floating(1, 1), _m(2, _v(501, 20003)), _v(4, 1), _v(5, cap), _v(6, 1), floating(9, 1))
    stacks = _m(2, _v(1, 1), _v(3, 1), _v(4, 1))
    effects = _m(3, _m(1, _v(1, code), *params), tags)
    config = _m(21, _m(1, rules, stacks, effects, _m(4), _m(5), _v(6, 30001)))
    title = _m(11, _text(1, name))
    record = _m(1, _v(1, key), _v(2, 1), _m(4, _v(1, 1), title), _m(4, _v(1, 6), config))
    mirror = _m(1, _v(1, key), _v(2, key), _m(3, _v(1, 1), title if kind == 'outline' else _m(11)), _m(3, _v(1, 6), config))
    return (record, mirror, config)
