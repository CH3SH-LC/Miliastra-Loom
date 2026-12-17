from __future__ import annotations
from contracts import load, pairs
import entity_component_copy as copy
import entity_geometry as eg
import gil_container as g
import npc_ops
import system_ops as so
import template_edit as te
import world_ops as world
from types import SimpleNamespace
OPS = {'template.currency': {'description': '在超限关创建原生货币定义并登记货币页签。', 'required': ['id', 'name'], 'optional': []},
 'template.customShop': {'description': '创建自定义商店模板。可用 currency 指向本关货币，goods 填一件限量商品，buyback 填收购材料。两表为 '
                                        '[{item:材料ID, price:正整数}]。省略全部可选项建空店。editorSaleDefaults=true '
                                        '按编辑器重存结果省略出售行字段 6，默认保留旧版写法。静态商品表已按 7.2 数据类型检查，仍需在编辑器内验证交易。',
                         'required': ['id', 'name'],
                         'optional': ['currency', 'goods', 'buyback', 'editorSaleDefaults']},
 'entity.attachShop': {'description': '给动态物件或超限基础造物安装一个原生商店，序号 1。另用 702 打开交易界面。',
                       'required': ['entityId', 'shopId', 'name'],
                       'optional': []},
 'template.startCurrency': {'description': '在默认角色的空背包中配置原生初始货币，同步模板与实例。需要已登记的币种。',
                            'required': ['avatarId', 'currency', 'amount'],
                            'optional': []}}


def _v(number, value):
    return g.Field(number, g.WIRE_VARINT, value=value)


def _m(number, *kids):
    return g.Field(number, g.WIRE_LENGTH, data=g.encode_fields(kids))


def _text(number, name):
    return g.Field(number, g.WIRE_LENGTH, data=name.encode('utf-8'))
_CURRENCY = _m(4, _v(1, 41), _m(54, _m(1, _v(1, 100001), _v(2, 1), _m(4, _v(3, 4350), _m(4)))))
_SHOP = _m(4, _v(1, 48), _m(58, _m(1, _v(1, 1), _v(4, 1), _m(5), _m(6), _m(7), _v(10, 1), _v(11, 1))))
_SPEC = {'template.currency': (10, 11, 23, 3700, _CURRENCY), 'template.customShop': (15, 17, 28, 4000, _SHOP)}


def _ref(n, key):
    return _m(n, _v(1, 1), _v(2, key))


def _amount(n, currency, price):
    return _m(n, _ref(1, currency), *([_v(2, price)] if price else []))


def _wallet(group, *contents):
    return _m(group, _v(1, 33), _v(2, 1), _m(44, _ref(1, npc_ops._BAG), _m(3, *contents)))


def _bag_component(root, table, group):
    rows, record, parts = npc_ops._avatar(root, table)
    bag = so._one((p for p in g._all(parts, group) if npc_ops._num(p.children(), 1) == 33), '默认角色背包')
    return (rows, record, parts, bag)


def _check_coin(data, ident):
    so._require(te.id_type(ident) == 10 and so._template(data, ident).kind == 11, '需要本关原生货币')
    tabs, tab = _membership(data, 23, 3700)
    member = so.directory.Member(3700, ident)
    so._require(tab.members.count(member) == 1 and sum((t.members.count(member) for t in tabs)) == 1, '货币页签引用不唯一')
    so._require(so._template(data, npc_ops._BAG).kind == 12, '背包模板缺失')


def inspect_start_currency(data):
    root = g.parse_fields(so._payload(data))
    if g._all(root, 42):
        return []
    try:
        template = _bag_component(root, 4, 8)[-1]
        avatar = _bag_component(root, 5, 7)[-1]
        so._require(template.data == avatar.data, '角色背包与模板不一致')
        contents = so._field(so._field(template.children(), 44).children(), 3).children()
        entry = so._field(contents, 1).children()
        coin = npc_ops._num(so._field(entry, 1).children(), 2)
        count = npc_ops._num(entry, 2)
        _check_coin(data, coin)
        if not 0 < count <= 2147483647 or _wallet(8, _amount(1, coin, count)) != template:
            return []
    except (TypeError, ValueError, OverflowError):
        return []
    return [dict(avatarId=npc_ops._AVATAR, bagId=npc_ops._BAG, currency=coin, amount=count, runtimeVerified=False)]


def _start_currency(data, op):
    avatar = so._uint(op['avatarId'], '角色元件')
    coin = so._uint(op['currency'], '原生货币')
    count = so._uint(op['amount'], '初始数量')
    so._require(avatar == npc_ops._AVATAR, '仅支持默认角色')
    so._require(count <= 2147483647, '初始数量超出整数范围')
    _check_coin(data, coin)
    root = g.parse_fields(so._payload(data))
    for table, group in ((4, 8), (5, 7)):
        rows, record, parts, bag = _bag_component(root, table, group)
        so._require(bag == _wallet(group), '仅接受默认空背包，不能覆盖已有初始库存')
        parts[parts.index(bag)] = _wallet(group, _amount(1, coin, count))
        rows[rows.index(record)] = _m(1, *parts)
        old = so._field(root, table)
        root[root.index(old)] = _m(table, *rows)
    result = so._wrap(g.encode_fields(root))
    info = so._one(inspect_start_currency(result), '初始货币')
    so._require((info['currency'], info['amount']) == (coin, count), '初始货币读回失败')
    return (result, info)


def _catalog(data, op):
    editor_defaults = op.get('editorSaleDefaults', False)
    so._require(type(editor_defaults) is bool and ('editorSaleDefaults' not in op or op.get('goods')), 'editorSaleDefaults 必须为布尔值且需要一条出售商品')
    if not {'goods', 'currency', 'buyback'} & op.keys():
        return _SHOP
    coin = so._uint(op.get('currency'), '原生货币')
    so._require(te.id_type(coin) == 10 and so._template(data, coin).kind == 11, '需要本关原生货币')
    entries = [t.template_id for t in te.read_templates(data) if t.id_type == 8 and t.kind == 9]

    def price_list(name):
        rows = op.get(name, [])
        so._require(type(rows) is list, '价目表须为列表')
        prices = {}
        for row in rows:
            so._require(type(row) is dict and set(row) == {'item', 'price'}, '每条价格需要 item 和 price')
            item = so._uint(row['item'], '材料')
            price = so._uint(row['price'], '价格')
            so._require(item in entries and item not in prices, '材料须来自本关，且不能重复')
            so._require(price <= 2147483647, '价格超出交易整数范围')
            prices[item] = price
        return prices
    goods, buyback = (price_list('goods'), price_list('buyback'))
    so._require(len(goods) <= 1, '仅支持单件限量出售')
    so._require(not goods.keys() & buyback.keys(), '不同时收售同一种材料')
    rows = [_m(1, _ref(1, key), _v(2, 1), *([_v(3, 1)] if key in buyback or 'buyback' not in op else []), _amount(4, coin, buyback.get(key, 0))) for key in entries]
    sales = [_m(1, _v(1, 1), _ref(2, key), _v(3, 1), _v(4, 1), _amount(5, coin, p), *([] if editor_defaults else [_v(6, 1)]), _v(7, 1), _v(8, 1)) for key, p in goods.items()]
    return _m(4, _v(1, 48), _m(58, _m(1, _v(1, 1), _v(4, 1), _m(5, *rows), _m(6, *sales), _m(7), _v(10, 1), _v(11, 1))))


def inspect_catalog(data, key):
    shop = so._template(data, key)
    so._require(shop.kind == 17 and shop.id_type == 15, '需要商店模板')
    block = so._one(g._all(g.parse_fields(shop.entry_bytes), 4)[1:], '商店配置')
    if block == _SHOP:
        return {}
    body = so._field(so._field(block.children(), 58).children(), 1).children()
    currencies = set()
    result = {'goods': [], 'buyback': []}
    automatic = True
    for name, table, slot, cost in [('buyback', 5, 1, 4), ('goods', 6, 2, 5)]:
        for row in so._field(body, table).children():
            parts = row.children()
            item = so._field(so._field(parts, slot).children(), 2, 0).value
            amount = so._field(parts, cost).children()
            currencies.add(so._field(so._field(amount, 1).children(), 2, 0).value)
            if g._all(amount, 2):
                result[name].append(dict(item=item, price=so._field(amount, 2, 0).value))
            if name == 'buyback' and (not g._all(parts, 3)):
                automatic = False
            if name == 'goods' and (not g._all(parts, 6)):
                result['editorSaleDefaults'] = True
    if automatic and (not result['buyback']):
        del result['buyback']
    result['currency'] = so._one(currencies, '商店货币')
    so._require(_catalog(data, result) == block, '商店价目表超出支持范围')
    return result


def _instance(key, name):
    ref = _m(2, _v(1, 1), _v(2, key))
    return _m(7, _v(1, 35), _v(2, 1), _m(46, _m(1, _v(1, 1), ref, _text(3, name), _text(501, name))))


def inspect_shop(entity):
    indices = copy.wrapper_indices(entity.fields, 7, 35)
    if len(indices) != 1:
        return {}
    part = entity.fields[indices[0]]
    try:
        body = so._field(so._field(part.children(), 46).children(), 1).children()
        key = so._field(so._field(body, 2).children(), 2, 0).value
        name = so._field(body, 3).data.decode('utf8')
        if te.id_type(key) != 15 or _instance(key, name) != part:
            return {}
    except (TypeError, ValueError, OverflowError):
        return {}
    return {'nativeShop': {'shopId': key, 'shopIndex': 1, 'name': name, 'runtimeVerified': False}}


def _membership(data, tab_id, group):
    tabs = so._tabs(data)
    tab = so._get_tab(tabs, tab_id)
    so._require(tab.owner == 'root' and tab.type_code == 2 and all((m.group == group for m in tab.members)), '商店或货币页签类型不符')
    return (tabs, tab)


def _create(data, op):
    family, kind, tab_id, group, block = _SPEC[op['op']]
    if family == 15:
        block = _catalog(data, op)
    key = so._uint(op['id'], '交易配置编号')
    base = 1 << 30 | family << 22
    so._require(base < key < base + (1 << 22) and te.id_type(key) == family, '交易配置 ID 类型或编号不合法')
    so._require(all((t.template_id != key and (t.id_type != family or t.name != op['name']) for t in te.read_templates(data))), '交易配置 ID 或同类名称重复')
    if not any((tab.entry_id == tab_id for tab in so._tabs(data))):
        data, _ = so._tab(data, {'op': 'tab.create', 'tabId': tab_id, 'name': '未分类页签'})
    tabs, tab = _membership(data, tab_id, group)
    member = so.directory.Member(group, key)
    so._require(not any((member in row.members for row in tabs)), '交易配置在目录中已占用')
    content = te.build_entry(key, kind=kind, name=op['name'], blocks=(block,))
    edited = te.add_template(data, key, entry=content).blob
    entries = so._field(g.parse_fields(so._payload(edited)), 6).children()
    body = so._field(tab.raw, 3).children()
    entries[tab.index] = so._tab_body(tab, body + [_m(5, _v(1, group), _v(2, key))])
    output, final = so._tab_write(edited, tabs, entries)
    so._require(so._template(output, key).entry_bytes == content and so._get_tab(final, tab_id).members == tab.members + [member], '交易配置读回不一致')
    extra = inspect_catalog(output, key) if family == 15 else {}
    return (output, {'id': key, 'tabId': tab_id, 'group': group, 'runtimeVerified': False, **extra})


def _merchant(data, host):
    root = g.parse_fields(so._payload(data))
    actors = so._field(root, 8)
    rows = actors.children()
    row = so._one((r for r in g._all(rows, 1) if so._field(r.children(), 1, 0).value == host), '商人造物')
    return (root, actors, rows, row)


def inspect_merchant(data, host):
    row = _merchant(data, host)[-1]
    return inspect_shop(SimpleNamespace(fields=row.children()))


def _attach_creature(data, host, part):
    import creature_ops
    so._one((r for r in creature_ops.inspect(data) if r['id'] == host and r['sourceTemplate'] == r['template'] and (r['template'] in (30002006, 30002007))), '原生基础造物')
    root, actors, rows, row = _merchant(data, host)
    fields = row.children()
    so._require(not copy.wrapper_indices(fields, 7, 35), '已有商店，拒绝覆盖')
    fields.insert(copy.group_indices(fields, 7)[-1] + 1, part)
    rows[rows.index(row)] = _m(1, *fields)
    root[root.index(actors)] = _m(8, *rows)
    output = so._wrap(g.encode_fields(root))
    after = _merchant(output, host)[-1]
    so._require(after.children() == fields and inspect_merchant(output, host), '造物商店绑定读回失败')
    return (output, len(after.data) - len(row.data))


def _attach(data, op):
    host = so._uint(op['entityId'], '商店实体')
    key = so._uint(op['shopId'], '商店配置编号')
    inspect_catalog(data, key)
    tabs, tab = _membership(data, 28, 4000)
    member = so.directory.Member(4000, key)
    so._require(tab.members.count(member) == 1 and sum((t.members.count(member) for t in tabs)) == 1, '商店页签引用不唯一')
    before = eg.read_entity_records_blob(data)
    records = {r.entity_id: r for r in before}
    so._require(len(records) == len(before), '关卡实体编号重复')
    part = _instance(key, op['name'])
    if 1082130432 < host < 1086324736:
        so._require(host not in records, '造物与物件编号冲突')
        output, growth = _attach_creature(data, host, part)
        return (output, {'entityId': host, 'componentKind': 35, 'shopId': key, 'shopIndex': 1, 'bytesAddedToEntity': growth, 'runtimeVerified': False, 'hostRoot': 8})
    obj = world._object(records, host)
    so._require(not world._static_state(obj), '商店需要动态物件')
    so._require(not copy.wrapper_indices(obj.fields, 7, 35), '已有商店，拒绝覆盖')
    output, info = copy._append_wrapper(data, host, 7, 35, part)
    after = eg.read_entity_records_blob(output)
    expected = obj.fields.copy()
    expected.insert(copy.group_indices(expected, 7)[-1] + 1, part)
    so._require([r.entity_id for r in after] == [r.entity_id for r in before] and all((r.fields == (expected if r.entity_id == host else records[r.entity_id].fields) for r in after)), '商店组件写入后读回不一致')
    return (output, {'entityId': host, 'componentKind': 35, 'shopId': key, 'shopIndex': 1, 'bytesAddedToEntity': info['bodyGrowthBytes'], 'runtimeVerified': False})


def apply(data, op):
    action = op.get('op')
    if action not in OPS or set(op) - set(OPS[action]['optional']) != {'op', *OPS[action]['required']}:
        raise ValueError('商店配置参数不完整或出现未知字段')
    if g._all(g.parse_fields(so._payload(data)), 42):
        raise ValueError('交易工具仅支持超限关卡')
    if action == 'template.startCurrency':
        return _start_currency(data, op)
    text = op['name']
    so._require(type(text) is str and text.strip() and text.isprintable() and (len(text.encode('utf-16-le')) <= 64), '名称需要 1–32 个可见 UTF-16 单元')
    return (_create if action in _SPEC else _attach)(data, op)
