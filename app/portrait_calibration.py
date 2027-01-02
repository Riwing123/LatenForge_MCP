"""Read fitted references on the backend. Applying them remains an agent decision."""
import json
import math
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name('portrait_calibration.json').read_text(encoding='utf-8'))
VERSION = CATALOG['version']
RATIOS = {
    'height':'F10–152 / D','jaw':'J / D','eye':'两眼 E 均值 / D',
    'nose':'F98–327 / D','mouth':'L / D',
}


def context(features):
    """Attach only the definitions of conditions actually present in this request."""
    entries = list(features)
    parts = entries + [b for f in entries for b in f['technical'].get('branches', ())]
    tags = {k for f in parts for k in f['calibration'].get('conditions', {})}
    ratios = {k:dict(measure=v,limits=CATALOG['bounds'][k]) for k,v in RATIOS.items()
              if k+'Low' in tags or k+'High' in tags}
    info = dict(
        usage='at100 和 selections.q 已采用样片校准值，base 仅供比较。按原图另定方法或减量，'
              '不能把投影或代理量视为理想比例。proxy 项须目视确认目标，服装外缘只表示投影。',
        scope='保留 technical.scope 的解剖区域、核心和方向。对应的参考过渡宽度（motion）或局部有效半径'
              '（appearance）取 radius × basis 的实测像素，替代旧说明中同一维度的示例值。'
              '靠近保护边界时参考 min(该宽度, 0.8×可用距离)。p10p90 为样片分布。'
              '遇到遮挡和无效边界时重新定位或略过，保留锁定区。',
    )
    info['selection'] = (
        '仅在照片符合 conditions 的条件下，分别取默认与匹配项中较小的 at100 和 radius。'
        '用新的 at100 替换原值换算 q 一次，各条件不累乘。局部过渡带再缩短时复核位移梯度。'
        '可调用 app.portrait_calibration.suggest(guide, selection, scale_px=..., free_px=...)。')
    if tags:
        labels = {'oblique':'斜侧只测可见侧或中线','smiling':'微笑',
                  'uneven':'同尺度两颊中位 L* 差的绝对值≥8','body_turn':'肩点投影间距 / T < 0.58'}
        info['labels'] = {k:v for k,v in labels.items() if k in tags}
    if ratios:
        info['ratios'] = ratios
        info['ratioRule'] = '仅近正面可用，较低 Low 和较高 High 分别严格低于或高于 limits 的两个端点。'
    return info


def suggest(guide, selection, *, scale_px, free_px, conditions=(), ratios=None, peak_px=None,
            component=None, side=None, visibility=1., remaining=None):
    """Local estimate from a frozen guide, without reading the current catalog.

    scale_px is the *basis* length, free_px the measured usable distance.
    peak_px, if given, is the unconditioned peak travel at the supplied q.
    conditions can include oblique, smiling, uneven and body_turn. Pass
    front-view ratios only when reliable. The optional remaining budget is
    absolute in q units (fraction, degrees, or Lab points). For a branch use
    its own scale, unconditioned travel and side. Never apply the output twice.
    """
    feature = guide['features'][selection['id']]
    q = selection['q']
    if not math.isfinite(visibility) or not 0<=visibility<=1:
        raise ValueError('Invalid visibility')
    if remaining is not None and (not math.isfinite(remaining) or remaining<0):
        raise ValueError('Invalid remaining budget')
    conditions = set(conditions)
    side = side or selection['side']
    if side not in ('both','left','right') or selection['side'] not in (side,'both'):
        raise ValueError('Side outside selection')
    if component is not None:
        branch = next((b for b in feature['technical'].get('branches',()) if b['id']==component), None)
        target = next((t for t in guide.get('targets',())
                       if t['id']==component and t['index']==selection['index']), None)
        if not branch or not target:
            raise ValueError('Unknown portrait component')
        feature, q = branch, target['q']
        if side in target['excludeSides'] or (side=='both' and target['excludeSides']):
            visibility = 0.
    c = feature['calibration']
    settings = guide['geometry']['calibration']
    if not (math.isfinite(scale_px) and scale_px>0 and math.isfinite(free_px) and free_px>=0):
        raise ValueError('Expected positive scale and nonnegative clearance in pixels')
    if peak_px is not None and (not math.isfinite(peak_px) or peak_px < 0 or c['mode'] != 'motion'):
        raise ValueError('Expected a nonnegative peak travel for geometry only')
    skipped = conditions.intersection(feature.get('technical',{}).get('skipIf',{}))
    if skipped:
        visibility = 0.
    tags = conditions & {'oblique','smiling','uneven','body_turn'}
    if 'oblique' not in tags:
        for key,definition in settings.get('ratios',{}).items():
            if key not in (ratios or {}):
                continue
            v = ratios[key]
            if not math.isfinite(v) or v<=0:
                raise ValueError('Expected a positive finite projected ratio')
            low,high = definition['limits']
            if v<low:
                tags.add(key+'Low')
            elif v>high:
                tags.add(key+'High')
    variants = c.get('conditions',{})
    hits = sorted(tags & variants.keys())
    candidates = [c]+[variants[k] for k in hits]
    at100 = min(x['at100'] for x in candidates)
    typical = min(x['radius'] for x in candidates)*scale_px
    radius = min(typical,.8*free_px)
    weight = at100/feature['at100'] if radius else 0.
    if peak_px:
        weight = min(weight,.35*radius/(1.5*peak_px))
    elif peak_px is None and c['mode']=='motion':
        weight *= radius/typical
    if q is not None:
        q *= weight*visibility
        if remaining is not None:
            q = math.copysign(min(abs(q),remaining),q)
    return dict(q=None if q is None else round(q,8),radius_px=radius,matched=hits,skipped=sorted(skipped),
                at100=at100,unit=feature['unit'])
