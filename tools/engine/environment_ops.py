from __future__ import annotations
from contracts import load, pairs
import hashlib
import math
from dataclasses import replace
import field15_edit
import gil_container as g
import system_ops
import template_edit
OPS = {'environment.bake': {'description': '仅在超限关内将原生环境 1186988033 的副本固定到某时刻。先用 template.clone 复制原环境，再按 '
                                     '0≤hour<24 选择各通道最近的原生采样，同步固定值和全天关键帧。保留原模板、光照角度、天气和玩家设置。切换玩家环境另用节点 '
                                     '763，游戏内画面未验证。',
                      'required': ['id', 'hour'],
                      'optional': []}}
_DEFAULT = 1186988033
_STOCK = '29d5d5b3db850636b7c7915cadb3a26258e3bdaad2d0fca6815b7d3131816af4'
_TRACKS = {24, 25, 26, *range(29, 39), 41, 47, 49, 50, 54, 55, 56, 57}


def _payload(t):
    if t.kind != 26 or t.id_type != 27 or t.component_kinds != (1, 70):
        raise ValueError('需要含 70 号组件的环境模板')
    block = g._all(t.fields, 4)[1]
    if hashlib.sha256(block.data).hexdigest() != _STOCK:
        raise ValueError('仅支持已核验的 7.2 超限原生环境副本')
    return system_ops._field(block.children(), 75).children()


def _sample(track, when):
    parts = track.children()
    keys = []
    for key in g._all(parts, 3):
        point = key.children()
        time = system_ops._field(point, 2).children()
        at = sum((f.value * (60 if f.number == 1 else 1) for f in time))
        gap = abs(at - when)
        raw = next((v for v in point if v.number == 1), None)
        keys.append((min(gap, 1440 - gap), raw))
    selected = min(keys, key=lambda k: k[0])[1]
    fixed = [replace(selected, number=2)] if selected else []
    frame = [selected] if selected else []
    result = list(g._all(parts, 1)) + fixed
    for key in g._all(parts, 3):
        timestamp = system_ops._field(key.children(), 2)
        result.append(replace(key, data=g.encode_fields(frame + [timestamp])))
    return replace(track, data=g.encode_fields(result))


def apply(data, op):
    if set(op) != {'op', 'id', 'hour'} or op['op'] != 'environment.bake' or type(op['id']) is not int or (op['id'] <= _DEFAULT):
        raise ValueError('请先用 template.clone 复制原生环境，并指定副本 id 和 hour')
    hour = op['hour']
    if type(hour) not in (int, float) or not 0 <= hour < 24 or (not math.isfinite(hour)):
        raise ValueError('hour 须为 [0,24) 的小时数')
    root = g.parse_fields(system_ops._payload(data))
    if g._all(root, 42):
        raise ValueError('仅适用于超限关卡')
    ident = op['id']
    default = system_ops._template(data, _DEFAULT)
    _payload(default)
    template = system_ops._template(data, ident)
    if template.entry_bytes != template_edit.clone_entry(default.entry_bytes, template_id=ident, name=template.name):
        raise ValueError('目标不是原生环境的未修改副本')
    payload = _payload(template)
    settings = system_ops._field(payload, 1).children()
    sky = system_ops._field(settings, 1).children()
    baked = [_sample(track, hour * 60) if track.number in _TRACKS else track for track in sky]
    changed = [a.number for a, b in zip(sky, baked) if a != b]
    content = system_ops._edit(settings, 1, g.encode_fields(baked))
    output = system_ops._edit(payload, 1, content)
    updated = field15_edit.replace_record_payload(data, ident, output, block_index=1, payload_field=75).blob
    result = system_ops._template(updated, ident)
    component = g._all(result.fields, 4)[1]
    if not changed or system_ops._field(component.children(), 75).data != output or system_ops._template(updated, _DEFAULT).entry_bytes != default.entry_bytes:
        raise ValueError('环境采样读回不符')
    return (updated, {'id': ident, 'hour': hour, 'sampledChannels': sorted(_TRACKS), 'changedChannels': changed, 'runtimeVerified': False})
