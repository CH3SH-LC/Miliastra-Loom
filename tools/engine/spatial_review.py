from __future__ import annotations
from math import atan2, degrees, dist, hypot, sin, cos, radians, isfinite


def offsets(origin, target, yaw=0.0, setback=0.0):
    if len(origin) != 3 or len(target) != 3 or (not all((isfinite(x) for x in (*origin, *target, yaw, setback)))) or (setback < 0):
        raise ValueError('需要有限的三维坐标、朝向与非负后移量')
    dx, dy, dz = (b - a for a, b in zip(origin, target))
    yaw = radians(yaw)
    lateral = dx * cos(yaw) - dz * sin(yaw)
    forward = dz * cos(yaw) + dx * sin(yaw)
    depth = forward + setback
    return dict(meters=round(dist(origin, target), 3), horizontal=round(hypot(dx, dz), 3), lateral=round(lateral, 3), forward=round(forward, 3), vertical=round(dy, 3), offAxisDegrees=round(abs(degrees(atan2(lateral, depth))), 2) if depth > 0 else None)


def approach(origin, targets, radius, yaw=0.0):
    if not targets or not isfinite(radius) or radius <= 0:
        raise ValueError('需要巡逻端点与正数半径')
    lower, upper = (0.0, float('inf'))
    for pos in targets:
        off = offsets(origin, pos, yaw)
        gap = radius ** 2 - off['lateral'] ** 2 - off['vertical'] ** 2
        if gap < 0:
            return None
        reach = gap ** 0.5
        lower = max(lower, off['forward'] - reach)
        upper = min(upper, off['forward'] + reach)
    if upper <= lower:
        return None
    return [round(lower, 3), round(upper, 3)]


def review(view):
    report = dict(spawns=[], routes=[], runtimeVerified=False, assumptions='默认出生点沿 +Z 估算，以物件锚点计算。未模拟遮挡、镜头俯仰、模型尺寸和仇恨规则。')
    if view['mode'] != 'beyond':
        return report
    points = view.get('presetPoints', [])
    paths = view.get('managedPaths', [])
    for row in points:
        if row.get('kind') != 'spawn':
            continue
        refs = [r for r in points if r.get('kind') == 'preset' and r.get('id') == row.get('pointId') and ('position' in r) and r.get('defaultDirection')]
        if len(refs) != 1:
            report['spawns'].append(dict(index=row.get('index'), unresolved=True))
            continue
        pos = refs[0]['position']
        yaw = 0.0
        report['spawns'].append(dict(index=row['index'], position=pos, yaw=yaw))
        for guard in view.get('patrolGuards', []):
            found = [p for p in paths if guard.get('pathId') is not None and p.get('id') == guard['pathId']]
            if len(found) != 1 or 'position' not in guard:
                continue
            ends = [p['position'] for p in found[0].get('points', []) if p.get('position')]
            if len(ends) != 2:
                continue
            entry = dict(spawn=row['index'], guardId=guard['id'], pathId=guard['pathId'], spawnToGuard=offsets(pos, guard['position'], yaw)['meters'], endpointDistances=[offsets(pos, p, yaw)['meters'] for p in ends], length=round(dist(*ends), 3))
            sense = guard.get('engagement', {}).get('senseMeters')
            if isinstance(sense, (float, int)) and isfinite(sense) and (sense > 0):
                entry.update(senseMeters=sense, forwardWindowMeters=approach(pos, ends, sense, yaw))
            report['routes'].append(entry)
    return report
