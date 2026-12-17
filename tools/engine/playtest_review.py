from __future__ import annotations


def _has_node(value, definition):
    if isinstance(value, list):
        return any((_has_node(v, definition) for v in value))
    return isinstance(value, dict) and (value.get('node') == definition or any((_has_node(v, definition) for v in value.values())))


def advise(steps, *, creator_level=None):
    if creator_level is not None and (type(creator_level) is not int or creator_level < 1):
        raise ValueError('奇匠等级必须是正整数，未知时省略')
    operations = [step for step in steps if isinstance(step, dict)]
    applying = any((step.get('event') == 307 and _has_node(step.get('actions'), 297) for step in operations))
    notices = []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            continue
        op = step.get('op')

        def flag(key, reason, **facts):
            notices.append(dict(step=i, code=key, detail=reason, **facts))
        if op == 'achievement.configure':
            flag('ACHIEVEMENT_TRIAL', '成就使用独立的试玩数据。先核对奇匠权益，保存并在下次试玩引用同一成就存档。关卡文件不含此项试玩选择。', listedLevel=4, category='成就存档', eligibility='unknown' if creator_level is None else 'belowListedLevel' if creator_level < 4 else 'checkInEditor')
        if op in ('character.when', 'logic.when') and step.get('event') in (694, 695, 696):
            flag('EQUIPMENT_EVENT_HOST', '装备事件应挂在对应道具的节点图上。若只能在角色上取值，直接读取栏位，再以有效索引查询装备。')
        if op == 'patrol.deploy' and (not step.get('engagement')):
            flag('PATROL_RELATIONS', '此配方仅写入旧巡逻配置。另查阵营敌对关系、感知距离和脱战阈值。')
        if op == 'status.createBlank' and applying:
            flag('STATUS_LIFETIME', '交互触发施加时请核对实际角色、槽位和剩余时间。默认模板没有验证有效时长。')
        if op == 'projectile.configure' and (not step.get('layer')):
            flag('CONTACT_LAYER', '默认命中层在编辑器回存后仅含受击盒。碰撞目标若为普通物件，需显式匹配相应层。')
    return notices
