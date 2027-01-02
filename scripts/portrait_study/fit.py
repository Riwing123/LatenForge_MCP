"""Fit per-feature envelopes on train groups; evaluate on separate groups."""
from collections import Counter, defaultdict
import json

import numpy as np

from .measure import OBS
from .check_scope import audit
from .probes import NOMINAL
from .sources import ROOT

RADIUS = .80
STRAIN = .35
DERIVATIVE = 1.5
OUTPUT = ROOT/'app/portrait_calibration.json'
TABLE = ROOT/'docs/portrait-calibration-results.md'
LABELS = {'height':'网格高宽比','jaw':'下颌颧宽比','eye':'眼宽颧宽比','nose':'鼻翼颧宽比','mouth':'口宽颧宽比'}
VIEWS = ('oblique','smiling','uneven','body_turn')
PROXIES = {'eye.pupil','brow.balanced','face.under_chin','face.symmetry','nose.bridge',
           'body.chest','figure.definition','finish.bare','finish.bronze','tone.wheat','tone.tan',
           'tone.even','retouch.eyes','retouch.spots','retouch.teeth','retouch.under_eye','retouch.fold_shadow'}


def percentile(values,q):
    return float(np.percentile(values,q))


def grouped(rows,fun):
    # One vote per participant (Fashionpedia: per image), not per observation.
    groups = defaultdict(list)
    for t in rows:
        groups[t['group']].append(fun(t))
    return [float(np.median(v)) for v in groups.values()]


def shape_key(uid):
    if uid.startswith(('eye.', 'brow.','lift.eye','lines.eye','retouch.eyes','volume.eye')):
        return 'eye'
    if uid.startswith(('mouth.','lip.', 'lines.lip','retouch.teeth','lift.mouth','volume.corners')):
        return 'mouth'
    if uid.startswith(('nose.', 'volume.nose_side')):
        return 'nose'
    if uid.startswith(('contour.','face.jaw','face.chin','face.taper','lift.jaw')):
        return 'jaw'
    if uid.startswith(('face.','style.','ratio.','lift.')):
        return 'height'


def classify(rows):
    ref = [t for t in rows if t['view'] in ('neutral_front','diffuse') and not t['test']]
    bounds = {}
    for key in LABELS:
        vals = [t['geometry'][key] for t in ref if key in t['geometry']]
        bounds[key] = [round(percentile(vals,q),4) for q in (25,75)]
    for t in rows:
        if '3quarter' in t['view'] or t['view'].startswith('turn_'):
            t['tags'].append('oblique')
        if t['view'] in ('smiling_front','happy'):
            t['tags'].append('smiling')
        for k,(low,high) in bounds.items():
            if k in t['geometry']:
                v = t['geometry'][k]
                if v < low:
                    t['tags'].append(k+'Low')
                elif v > high:
                    t['tags'].append(k+'High')
    return bounds


def envelope(rows,uid,geo):
    radii = grouped(rows,lambda t:t['features'][uid][2]*RADIUS)
    r = round(percentile(radii,50),5)
    def limit(t):
        _,_,gap,gain,budget = t['features'][uid]
        if geo:
            budget = STRAIN*min(RADIUS*gap,r)/DERIVATIVE
        return budget/gain
    cap = percentile(grouped(rows,limit),20)
    ref = NOMINAL[uid]['at100']
    return min(ref,round(cap,2)),r,[round(percentile(radii,q),5) for q in (10,90)]


def estimate(uid,rows):
    raw = NOMINAL[uid]
    geo = raw['technical']['operation'] in ('warp','mixed')
    train = [t for t in rows if not t['test']]
    test = [t for t in rows if t['test']]
    assert train and test, uid
    basis,note = train[0]['features'][uid][:2]
    assert all(t['features'][uid][:2]==[basis,note] for t in rows)
    base = raw['at100']
    value,radius,interval = envelope(train,uid,geo)
    fit_n = len({t['group'] for t in train})
    test_n = len({t['group'] for t in test})
    tags = list(VIEWS)
    key = shape_key(uid)
    if key:
        tags.extend([key+'Low',key+'High'])
    conditions = {}
    for tag in tags:
        subset = [t for t in train if tag in t['tags']]
        n = len({t['group'] for t in subset})
        if n<20 or len(subset)==len(train):
            continue
        v,r,_ = envelope(subset,uid,geo)
        if geo and r < radius:
            # A narrower transition must not increase the peak gradient.
            v = min(v,round(value*r/radius,2))
        if v<.97*value or r<.97*radius:
            conditions[tag] = dict(at100=min(value,v),radius=min(radius,r),n=n)
    record = dict(base=base,at100=value,basis=basis,radius=radius,p10p90=interval,
                  measure=note,mode='motion' if geo else 'appearance',
                  evidence='proxy' if uid in PROXIES or uid.startswith(('lines.','volume.')) else 'projection' if geo else 'local',
                  train=fit_n,test=test_n,images=len(rows))
    if conditions:
        record['conditions'] = conditions

    def test_limits(t):
        _,_,gap,gain,budget = t['features'][uid]
        candidates = [record]+[c for tag,c in conditions.items() if tag in t['tags']]
        r = min(x['radius'] for x in candidates)
        v = min(x['at100'] for x in candidates)
        if geo:
            budget = STRAIN*min(RADIUS*gap,radius)/DERIVATIVE
        old = int(base*gain>budget)
        default = int(value*gain>budget)
        if geo:
            budget = STRAIN*min(RADIUS*gap,r)/DERIVATIVE
        adjusted = int(v*gain>budget)
        return old,default,adjusted

    scores = [test_limits(t) for t in test]
    summary = dict(testImages=len(test), old=sum(x[0] for x in scores),
                   new=sum(x[1] for x in scores), adaptive=sum(x[2] for x in scores))
    return record,summary


def display(rows,model,results):
    controls = json.loads((ROOT/'app/portrait_controls.json').read_bytes())
    stages = model['features']
    changed = sum(a['base']!=a['at100'] for a in stages.values())
    counts = Counter()
    for item in results.values():
        counts.update(item)
    held = sum(t['test'] and bool(t['features']) for t in rows)
    proxies = sum(a['evidence']=='proxy' for a in stages.values())
    conditional = sum('conditions' in a for a in stages.values())
    out = ['# 人像调整逐项实测表','',
           '由 python -m scripts.portrait_study.fit 生成。方法、许可、适用边界见[校准说明](portrait-calibration.md)。','',
           f"共 {len(rows)} 张输入，{sum(bool(t['features']) for t in rows)} 张至少贡献一项测量。"
           f"共 {len(stages)} 项，{changed} 项收低满档，{len(stages)-changed} 项保留原值。每项都拟合了范围。",'',
           f"{conditional} 项另有分层建议，{proxies} 项依赖缺少语义标注的代理测量。"
           f"留出组 {held} 张有效照片共贡献 {counts['testImages']} 个项目与照片组合。"
           f"同一工程约束下，旧满档超出余量 {counts['old']} 次，新满档 {counts['new']} 次，"
           f"使用适用的分层建议后 {counts['adaptive']} 次。重复观测有关联，且限制值越低越容易满足约束。"
           "这些计数只衡量余量，不能评价哪种效果更好看。",'',
           '## 观测覆盖','',
           '| 来源或视图 | 输入照片 | 有测量 | 留出照片中有测量 |',
           '| --- | ---: | ---: | ---: |']
    for view,count in Counter(t['view'] for t in rows).items():
        selected = [t for t in rows if t['view']==view and t['features']]
        out.append(f"| {view} | {count} | {len(selected)} | {sum(t['test'] for t in selected)} |")
    out += ['','## 额外核验','',
            '伦敦正面中性照中，以人工模板的眼角和嘴角为参照。下表列出留出组每张照片同区平均定位误差占颧宽的比例。','',
            '| 测量 | 照片数 | P50 | P90 |','| --- | ---: | ---: | ---: |']
    for key,label in [('eyeError','四个眼角'),('lipError','两个嘴角')]:
        vals = [t['geometry'][key]*100 for t in rows if t['test'] and key in t['geometry']]
        out.append(f'| {label} | {len(vals)} | {percentile(vals,50):.2f}% | {percentile(vals,90):.2f}% |')
    pairs = defaultdict(dict)
    for t in rows:
        if t['test'] and t['view'] in ('spot','diffuse') and 'lightDelta' in t['geometry']:
            pairs[t['group']][t['view']] = t['geometry']['lightDelta']
    paired = [p for p in pairs.values() if len(p)==2]
    values = [np.median([p[k] for p in paired]) for k in ['diffuse','spot']]
    out += ['',f'IMM 留出组有 {len(paired)} 对完整布光测量。两颊明度绝对差的中位数在漫射光下为 {values[0]:.2f} L*，加侧灯后为 {values[1]:.2f} L*。','',
            '## 分层边界','',
            '以校准组正面中性照计算四分位。下表给出进入上下四分位的留出中性照数量。只按可见投影分组。','',
            '| 量 | P25 | P75 | 较低 | 较高 |','| --- | ---: | ---: | ---: | ---: |']
    neutral = [t for t in rows if t['test'] and t['view'] in ('neutral_front','diffuse')]
    for k,(lo,hi) in model['bounds'].items():
        out.append(f"| {LABELS[k]} | {lo} | {hi} | {sum(k+'Low' in t['tags'] for t in neutral)} | {sum(k+'High' in t['tags'] for t in neutral)} |")
    out += [''] + audit(model)
    out += ['## 满档约束检查','',
            '每行一项。拟合和留出按人分组，服装人像按图分组。范围为相对基准长度的建议值，中括号为 P10 至 P90。'
            '几何项取过渡宽度，外观项取局部有效半径。最后三列统计留出照片在满档下超过工程余量的次数。'
            '旧值与新值使用相同的实测范围，分层列再使用适用条件下的强度及范围。计数反映代理指标，不能当作画面瑕疵率或审美通过率。','']
    for group in controls['groups']:
        out += [f"### {controls['categories'][group['category']]} · {group['name']}",'',
                '| 项目 | 旧→新 | 范围与基准 | 测量对象 | 拟合/留出组 | 留出图 | 旧 | 新 | 分层 |',
                '| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |']
        for item in group['items']:
            k = item['id']
            a,s = stages[k],results[k]
            lo,hi = a['p10p90']
            note = a['measure']+('（代理）' if a['evidence']=='proxy' else '')
            out.append(f"| {item['label']} {k} | {a['base']}→{a['at100']} {NOMINAL[k]['unit']} | "
                       f"{a['radius']} [{lo}, {hi}] × {a['basis']} | {note} | {a['train']}/{a['test']} | "
                       f"{s['testImages']} | {s['old']} | {s['new']} | {s['adaptive']} |")
        out.append('')
    return '\n'.join(out)


def main():
    rows = json.loads(OBS.read_bytes())
    bounds = classify(rows)
    features,results = {},{}
    by_feature = defaultdict(list)
    for t in rows:
        for uid in t['features']:
            by_feature[uid].append(t)
    for uid in NOMINAL:
        features[uid],results[uid] = estimate(uid,by_feature[uid])
    model = dict(version=3,baseVersion=2,bounds=bounds,features=features)
    OUTPUT.write_text(json.dumps(model,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
    TABLE.write_text(display(rows,model,results),encoding='utf8')
    print('Fitted',len(features),'changed',sum(a['base']!=a['at100'] for a in features.values()))
    print('Sums over correlated observations', {k:sum(t[k] for t in results.values()) for k in next(iter(results.values()))})


if __name__=='__main__':
    main()
