from __future__ import annotations
from contracts import load, pairs
from datetime import datetime
from copy import deepcopy
import struct
import graph_ops as g
OPERATORS = {(208, 2): 304,
 (291, 1): 1701,
 (292, 1): 1700,
 (293, 1): 1702,
 (294, 1): 1704,
 (295, 1): 1703,
 (296, 1): 1705,
 (321, 1): 1706,
 (322, 1): 1707,
 (200111, 8): 401,
 (200112, 8): 400,
 (200113, 8): 402,
 (200114, 9): 401,
 (200115, 9): 400,
 (200116, 9): 402}
NAMED_CONSTANTS = {191: struct.unpack('<f', struct.pack('<I', 1078531719))[0], 192: (0, 0, 0), 193: (0, 1, 0), 194: (0, -1, 0), 195: (-1, 0, 0), 196: (1, 0, 0), 197: (0, 0, 1), 198: (0, 0, -1)}


def named_constant(definition):
    value = NAMED_CONSTANTS[definition]
    return {'vector3': list(value)} if isinstance(value, tuple) else value


def check_named(definition, value):
    expected = named_constant(definition)
    if definition == 191:
        valid = type(value) in (int, float) and 3 < value < 4 and (struct.pack('<f', value) == struct.pack('<f', expected))
    else:
        valid = value == expected and all((type(v) in (int, float) for v in value['vector3']))
    require(valid, f'{definition} 是固定常量，仅允许编辑器的值 {expected}。自定义值请使用普通数值或向量端口。')


def fill_named(node, kind):
    if kind == 20000 and node.get('def') in NAMED_CONSTANTS:
        inputs = node.setdefault('inputs', {})
        require(isinstance(inputs, dict), 'inputs 必须是端口映射')
        check_named(node['def'], inputs.setdefault('0', named_constant(node['def'])))


def require(test, message):
    if not test:
        raise ValueError(message)


def equivalent(key, overrides=()):
    from copy import deepcopy
    return {'steps': deepcopy(load('recipes')[key]['equivalent'])}


def check_domains(node):
    d = node['def']
    values = node.get('inputs', {})
    if d in NAMED_CONSTANTS:
        check_named(d, values.get('0'))
    for index, value in values.items():
        if (d, int(index)) in OPERATORS:
            require(value == OPERATORS[d, int(index)], '枚举值与节点运算或攻击形状冲突')

    def number(ix):
        raw = values.get(str(ix))
        if isinstance(raw, dict):
            raw = raw.get('value')
        return g._number(raw)
    if d in (206, 208, 200014, 200187):
        require(number(1 if d < 200000 else 2) != 0, '除法或取模的除数不能为零')
    if d == 215:
        require(number(0) > 0 and number(1) > 0 and (number(1) != 1), '对数真数须为正，底数须为正且不为一')
    if d == 221:
        require(number(0) >= 0, '算术平方根须为非负数')
    if d in (7, 257, 200032, 200190):
        require(number(0) <= number(1), '随机数下限不能超过上限')
    if d in (200050, 200110, 200302, 200312):
        g._integer(values.get('0'), '启用的筛选项数量', 1, 10)
    if d == 222:
        require(number(1) <= number(2), '范围下限不能超过上限')
    if d in (294, 295, 200097, 200098, 200207, 200208):
        require(abs(number(0 if d < 200000 else 1)) <= 1, '反正弦和反余弦输入应在 [-1, 1] 范围内')
    if d == 753:
        datetime(*(g._integer(values.get(str(i)), '日期时间', 0) for i in range(6)))
    if d == 79:
        times = values.get('3')
        require(isinstance(times, dict) and isinstance(times.get('list'), list) and times['list'], '定时器序列不能为空')
        seconds = [g._number(t) for t in times['list']]
        require(seconds[0] > 0 and all((b - a >= 0.03 - 1e-07 for a, b in zip(seconds, seconds[1:]))), '定时器须以正数起始，时间点依次递增且间隔至少 0.03 秒')
    if d == 632:
        require(number(2) > 0 and number(5) <= number(6) and (number(8) <= number(9)), '卡牌选择时长或上下限无效')
