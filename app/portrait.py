"""Backend-only aesthetic guidance for the picker controls and agent lookups.

This module has no studio, model or rendering dependencies.  A reference is a
magnitude in image space, never a command to the pixel engine.
"""
import json
from collections import defaultdict
from pathlib import Path
from .portrait_calibration import CATALOG
from .portrait_plan import POLICY, reviewed, targets
from .portrait_geometry import context as geometry_context

_CONTROLS = json.loads(Path(__file__).with_name('portrait_controls.json').read_text(encoding='utf-8'))
_GUIDE = json.loads(Path(__file__).with_name('portrait_features.json').read_text(encoding='utf-8'))
VERSION = 4  # guidance schema, independent of the fitted reference table
if (CATALOG['baseVersion'] != _GUIDE['version'] or
        CATALOG['features'].keys() != _GUIDE['features'].keys()):
    raise ValueError('Portrait calibration and feature definitions are out of sync')
FEATURES = {}
_BY_CHOICE = {}
_PRESETS = {}
for group in _CONTROLS['groups']:
    name = _CONTROLS['categories'][group['category']] + ' · ' + group['name']
    for entry in group['items']:
        key = (name, entry['label'])
        uid = entry['id']
        if uid in FEATURES or key in _BY_CHOICE:
            raise ValueError(f'Duplicate portrait feature {uid} / {key}')
        feature = _GUIDE['features'][uid]
        calibrated = CATALOG['features'][uid]
        if feature['at100'] != calibrated['base'] or not 0 < calibrated['at100'] <= feature['at100']:
            raise ValueError(f'Invalid portrait calibration for {uid}')
        FEATURES[uid] = dict(entry, **feature, group=name, category=group['category'],
                             page=group['page'], mode=group['mode'])
        FEATURES[uid].update(at100=calibrated['at100'], calibration=calibrated)
        _BY_CHOICE[key] = uid
        _PRESETS[' · '.join(key)] = uid
        if 'legacy' in entry:
            _PRESETS[entry['legacy']] = uid
if FEATURES.keys() != _GUIDE['features'].keys():
    raise ValueError('Portrait controls and feature definitions are out of sync')
FEATURES = reviewed(FEATURES)

# Documented pre-catalog spellings only. Labels such as 大小 and 经典 are ambiguous.
_ALIASES = {('修脸 · 脸型', '下颌'): 'face.jaw_width', ('美肤', '磨皮'): 'skin.smooth'}
_POLICY = (
    '以下为可调整的审美参考。以本次明确要求和保护区为先，结合个人偏好与原片逐人判断。'
    '仅处理选中目标，局部明确方向优先于综合风格。index 从 0 对应 portrait，左右按画面，'
    'direction 定方向，reference = at100 × 强度绝对值 / 100，单位见 unit，仅表示主指标变化量的绝对值。'
    '百分比以 measure 所述原片尺度为基准，单侧位移与总宽度变化要区分。'
    '几何量先换成等比例像素，再按人物自身横纵轴判断。顺逆时针按画面，眼尾和眉尾上扬按各侧判断。'
    '色差和反差只在同光照、同尺度下比较。Lab 用相同白点，L* 代表明度，+a* 偏红，+b* 偏黄。'
    '参考值不等于必须达到的目标或像素位移，不能套用到次要部位。未给强度时按图判断。'
    'overlaps 指向可能重复的选择序号，在同一侧联合考虑，不累加相同变化。'
    '关键点只辅助定位，先核实原图中的边界、光照、透视和遮挡。自主决定方法、幅度与保护区，'
    '可减量、改用光影或跳过不适用项并说明。核对身份、表情、皮肤纹理、背景和邻近人物。'+POLICY
)


def lookup(query=''):
    """List identifiers, or fetch matching definitions by ID, group or Chinese label."""
    query = query.strip()
    if not query:
        return dict(version=VERSION, index=[
            {k: f[k] for k in ('id', 'group', 'label')} for f in FEATURES.values()])
    matches = [f for f in FEATURES.values()
               if query in (f['id'], f['group'], f['label'], f['group'] + ' · ' + f['label'])]
    return dict(version=VERSION, policy=_POLICY, features=matches, geometry=geometry_context(matches))


def _resolve(choice):
    group, label = choice['group'], choice['label']
    key = (group.replace('3D 丰唇', '3D丰唇').replace('3D 隆鼻', '3D隆鼻'), label)
    return _BY_CHOICE.get(key) or _ALIASES.get(key)


def guidance(choices, preset='', *, source='enqueue'):
    """Freeze only the requested definitions. Preserve the caller's original draft."""
    selected, unmatched, definitions = [], [], {}
    axes = defaultdict(list)
    legacy = not choices
    if legacy:
        if preset not in _PRESETS:
            return None
        # Old preset-only clients sent no magnitude or side.
        choices = [dict(value=None, side='both', direction=None)]
    for index, choice in enumerate(choices):
        value = choice['value']
        if value == 0:
            continue
        uid = _PRESETS[preset] if legacy else _resolve(choice)
        if not uid:
            unmatched.append(index)
            continue
        f = FEATURES[uid]
        direction = choice.get('direction', '增强')
        if direction == '增强' and f.get('ends'):
            direction = f['ends'][int(value > 0)]
        if not legacy and direction not in f.get('ends', ['增强']):
            unmatched.append(index)
            continue
        definitions[uid] = {k: f[k] for k in (
            'group', 'label', 'mode', 'ends', 'paired', 'goal', 'measure', 'at100',
            'unit', 'strategy', 'protect', 'when', 'technical', 'calibration') if k in f}
        side = choice.get('side', 'both')
        amount = None if legacy else round(f['at100'] * abs(value) / 100, 4)
        # A positive slider may mean a decrease (e.g. 窄脸). Resolve the
        # direction first, then let this feature's formula define the vector.
        sign = -1 if f.get('ends') and direction == f['ends'][0] else 1
        q = None if legacy else round(sign * amount / (100 if f['unit'] == '%' else 1), 6)
        selected.append(dict(index=None if legacy else index, id=uid, side=side, direction=direction,
                             strength=None if legacy else abs(value),
                             reference=amount, q=q))
        for axis in f.get('overlap', []):
            axes[axis].append((index, side))

    if not selected:
        return None
    # A bilateral request may interact independently with either side. Opposite
    # unilateral requests are never collapsed into one adjustment.
    overlaps = set()
    for entries in axes.values():
        for target in ('left', 'right'):
            indices = tuple(i for i, side in entries if side in ('both', target))
            if len(indices) > 1:
                overlaps.add(indices)
    return dict(version=VERSION, source=source, policy=_POLICY, features=definitions, selections=selected,
                geometry=geometry_context(definitions.values()),
                targets=targets(definitions, selected),
                overlaps=[list(t) for t in sorted(overlaps)], unmatched=unmatched)


# Language hints route to reference definitions only. They never synthesize
# a selection, slider value or a command from the user's free-form prompt.
_TERMS = {
    'style.bold':('英气','英姿','剑眉星目','飒爽','heroic'),
    'style.fresh':('少年感','少年气','少年风','清爽少年'),
    'style.youthful':('幼态','幼感','娃娃脸','幼颜','babyface'),
    'style.soft':('淡颜','清淡感'), 'style.classic':('经典脸型','经典美型'),
    'face.slim':('瘦脸','脸瘦','脸小一点','slim face'),
    'face.taper':('v脸','v型脸','v形脸'),'face.jaw_width':('下颌宽','下颌角','收下颌'),
    'face.chin_length':('下巴短','下巴长','缩短下巴','拉长下巴'),
    'eye.size':('放大眼睛','大眼','眼睛大','bigger eyes'),
    'eye.tilt':('眼尾上扬','眼尾下垂'), 'mouth.smile':('笑一点','微笑','smile'),
    'skin.smooth':('磨皮','柔肤','smooth skin'), 'skin.texture':('皮肤纹理','皮肤质感'),
    'retouch.spots':('祛痘','去痘','祛斑','去斑'), 'retouch.teeth':('牙齿白','美白牙齿'),
    'retouch.under_eye':('黑眼圈',),'tone.even':('均匀肤色','肤色均匀'),
    'body.waist':('瘦腰','收腰'),'body.leg_length':('腿长','拉长腿','长腿')
}


def request_context(axes,choices,guide,person,prompt,tool,model=None):
    """Give the coding agent the saved baseline, independent of UI selection."""
    import re
    text = re.sub(r'\s+',' ',prompt.strip().lower())
    matches = []
    for uid,f in FEATURES.items():
        label = f['label'].lower()
        words = _TERMS.get(uid,())
        if len(label)>=3 or label in ('剑眉','薄唇','眼距','鼻翼','瘦腿','瘦身','亮眼','白牙','眉峰','颧骨'):
            words = (*words,label)
        for word in words:
            at = text.find(word)
            if at<0:continue
            prefix = re.split(r'[，。；,;.!！\n]',text[:at])[-1]
            if not re.search(r'(不要|不用|别|禁止|避免|不想|无需|保留|without|do not).{0,6}$',prefix):
                matches.append((at,uid))
            break
    if not (guide or matches or tool in ('修形','shape','portrait')):return None
    local = [dict(id=a['id'],model=a.get('model','face'),person=a['person'],side=a['side'],
                  value=a['value'],version=a.get('version',1),
                  **({'tuning':a['tuning']} if 'tuning' in a else {})) for a in axes]
    applied,pending=[],[]
    for s in (guide or {}).get('selections',()):
        index=s['index']
        if index is None:continue
        selected=choices[index]
        done=any(a['person']==person and a['id']==s['id'] and a['value']==selected['value']
                 and a['side'] in ('both',s['side']) for a in local)
        (applied if done else pending).append(index)
    result=dict(mode='refine' if applied else 'requested' if guide else 'free',
                person=person,baseline=local,applied=applied,pending=pending,
                policy='以原文和当前正式成片为准。baseline 为已经渲染的调整，保留原有版本、人物与未指定区域。'
                       'applied 和 pending 对应 portrait 的零基序号。已生效项只优化余量，不按原数值再做一遍。'
                       '待处理项须核实实际可见区域。face 与 pose 序号分别计数，不跨模型假定为同一人。'
                       '纯文字按语境、否定、保护要求、已存审美偏好和照片自主设计方案及算法。关键词仅供查阅，'
                       '不得据此自动加选、套用风格或推断强度。必要时用 pc_portrait_features 或 app.portrait.lookup 查其余特征。')
    if model:result['model']=model
    if not guide:
        result['library'] = sorted({f['group'] for f in FEATURES.values()})
    ids = [uid for _,uid in sorted(matches) if uid not in (guide or {}).get('features',{})][:5]
    if ids:
        selected = {uid:FEATURES[uid] for uid in ids}
        result['references'] = dict(features=selected,geometry=geometry_context(selected.values()))
    return result
