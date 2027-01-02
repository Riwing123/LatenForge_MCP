"""Per-control review and optional alternate measurements for agent guidance.

The base catalog describes ONE measurement per row. Branches use that row's
original measurement and calibration (never recursive style expansion).
Signed gains are editable engineering starting points, not population norms.
"""
import json
from pathlib import Path

REVIEW = json.loads(Path(__file__).with_name('portrait_review.json').read_text(encoding='utf8'))
# These describe the individual reference measurement only. A caller can
# supply observations to suggest(); a landmark alone cannot establish them.
SKIP = {
    'style.bold': dict(dense_brow='实眉已浓或有深色眉妆',hard_brow_light='眉区已有硬光反差'),
    'style.youthful': dict(short_chin='颏段已经短圆',open_mouth='张口',low_angle='仰拍'),
    'style.fresh': dict(flat_brow='眉身已平顺',raised_brow='主动挑眉'),
    'style.soft': dict(soft_edge='妆缘原本低反差'),
    'eye.height': dict(closed_eye='闭眼或主动眯眼'),
    'eye.tilt': dict(hidden_canthus='外眦被挡'),
    'face.jaw_edge': dict(hard_jaw_light='颌缘已经高反差'),
    'nose.natural': dict(clipped_bridge='鼻背剪切或缺失可辨亮带'),
}
# id -> [(measurement, signed share of that measurement's scale, local evidence)]
OPTIONS = {
    'style.bold': [
        ('brow.tilt', .80, '眉尾无力且非挑眉时，沿本侧头尾弦顺势上收，已有斜度则保留'),
        ('brow.peak', .32, '眉峰不清且眉眼净距允许时整理外段折点，避开弧高已大的眉'),
        ('eye.tilt', .30, '仅外眦走向被轻微下坠打断且保留眼型时，瞳孔与内眦固定'),
        ('nose.root', .34, '山根过渡松散且存在真实中脊亮带，同光而非鼻托投影'),
        ('nose.natural', .58, '鼻背亮带不连续时按原光向整理，不画新的高光'),
        ('face.smooth_curve', .24, '颧颊到下颌有零碎折点时平顺局部，保留骨性颧点'),
        ('face.jaw_edge', .65, '颌颈边界层次不足且可见时整理，已有硬边不加深'),
        ('contour.balance_chin', .25, '颌角至颏侧不连贯时只校正异常折点，不默认变尖或收窄')],
    'style.fresh': [
        ('brow.tilt', .38, '尾段低垂且中段平顺时轻提末端，保留眉身厚度'),
        ('retouch.under_eye', .24, '有非结构性眼下暗沉，保留卧蚕和笑纹'),
        ('finish.original', .62, '同光颊区有打断肤色的斑驳，保留毛孔'),
        ('contour.soften', .36, '颧到下颌杂弯干扰轮廓，只减小异常角变'),
        ('face.jaw_edge', .38, '软光中下颌支撑不清时恢复已有边界，不扩大下颌角')],
    'style.youthful': [
        ('face.chin_tip', -.41, '尖窄且颏垫两侧可见时轻圆颏底，避免对短颏再缩短'),
        ('contour.soften', .44, '仅柔化突兀的颊颏折角，已有圆弧不变'),
        ('volume.mid', .52, '面中真实轻凹时补足颊面承托，保留颧骨投影'),
        ('eye.height', .23, '睁眼且上下睑净空可用时轻圆开口，保持虹膜尺度和视线'),
        ('brow.vertical', .22, '眉压眼且无主动皱眉时舒展眉眼间隙，不造惊讶表情')],
    'style.classic': [
        ('face.smooth_curve', .45, '侧缘局部凹凸比宽度更明显时替代主项'),
        ('contour.balance_chin', .40, '颏侧异常转折主导时只做这一处')],
    'style.soft': [
        ('finish.bare', .55, '颊面存在过硬的妆色接缝，不淡化原生肤色'),
        ('contour.soften', .20, '原轮廓有孤立硬折才柔化，不收窄整脸')],
    'contour.balance_chin': [
        ('face.chin_tip', -.28, '若仅底部过尖则替代主项，不与宽度修正叠加')],
    'face.hair_frame': [('ratio.crown', .30, '仅发顶也扁塌且有画幅余量时补顶，不移动发际线')],
    'face.under_chin': [('face.smooth_curve', .25, '仅限已辨认的颏下外缘，不能借用其他面部区域')],
    'nose.natural': [('nose.root', .36, '鼻根到鼻背衔接断开但光源连续时仅补根端')],
    'nose.upturned': [('nose.natural', .27, '轻抬鼻尖后仅顺原光修复鼻背末端过渡')],
    'brow.arched': [('brow.thickness', -.27, '只收尾端过厚毛束，不压眉身')],
    'brow.willow': [('brow.balanced', .60, '弧线不连贯时顺毛流拟合'),
                    ('brow.length', .30, '仅在眉尾过短且有真实毛流时延展')],
    'brow.straight': [('brow.peak', -.34, '直段弧度过大时仅减去额外弧高，保留自然峰点'),
                      ('brow.thickness', .23, '仅眉身稀薄且可保留真实毛流时')],
    'lip.petal': [('mouth.cupid', .58, '中央双峰弱且未被妆面截断时调整峰谷差')],
    'lip.pout': [('mouth.dimension', .39, '已有可辨唇珠受光时强调中央圆面')],
    'lip.full': [('mouth.dimension', .28, '外侧唇缘在原光下层次不足时')],
    'mouth.expression': [('lift.mid', .35, '仅随原有颊肌运动，减笑时反向且不超过原笑意'),
                         ('lift.eye', .18, '仅随原有外眶笑肌纹理，睑裂不变，减笑不造下垂')],
    'finish.fresh': [('finish.blush', .38, '颊面血色偏弱且原妆不红时')],
    'finish.cream': [('finish.original', .65, '另有低频杂色时仅调色度'),
                     ('finish.dewy', .25, '宽柔光泽不足且有真实亮面时')],
    'finish.soft': [('finish.original', .55, '不均匀肤色与中频起伏分开估计')],
    'finish.satin': [('finish.matte', .38, '另有大片反光，仅调不同尺度')],
    'finish.bare': [('skin.texture', .22, '已有皮纹但妆缘处微反差偏低才恢复')],
    'finish.body': [('tone.even', .38, '仅同人可见身体皮肤杂色，不跨衣边')],
    'finish.dewy': [('skin.glare', .38, '孤立小颗粒油光打断宽亮带时')],
    'finish.bronze': [('tone.warm', .48, '仅借暖调，限同光偏冷皮区，不联动提亮'),
                      ('finish.dewy', .32, '有真实的宽面反光且尚有高光余量')],
    'tone.rose': [('retouch.brighten', .50, '仅中间调尚有亮度余量的面颈')],
    'tone.cool': [('retouch.brighten', .52, '中调偏暗且高光未剪切时')],
    'tone.warm': [('retouch.brighten', .48, '暖光下仍需提亮的中调')],
    'tone.wheat': [('tone.warm', .56, '仅借暖调，以同人暖皮区为上限，不联动提亮')],
    'tone.tan': [('tone.even', .18, '仅修深肤处理后的面颈色差接缝')],
    'figure.classic': [('body.hips', .38, '仅髋弧突变主导时替代同段修正'),
                       ('body.relax_shoulders', .45, '仅肩带出现异常折点时')],
    'figure.slender': [('body.arm', .65, '独立可见上臂或前臂代替全身通用宽度'),
                       ('body.leg_width', .68, '独立可见腿段代替全身通用宽度')],
    'figure.hourglass': [('body.hips', .40, '比值调整后只校正胯弧连接，不再改宽度')],
    'figure.posture': [('body.relax_shoulders', .53, '全身倾角校正后仍有肩线紧缩时')],
    'figure.lean': [('body.waist', .38, '腰部为主要外凸段时替代全身估计'),
                    ('body.arm', .42, '上臂为主要外凸段时替代全身估计')],
    'proportion.balance': [('proportion.head_shoulders', .36, '头肩可比且主因在头肩时择一'),
                            ('proportion.legs', .49, '有完整站姿且主因在腿段时择一')],
}
for family, parts in {
    'lines': 'nasolabial neck eye lip forehead',
    'volume': 'mid eye nasolabial forehead corners chin nose_side',
    'lift': 'eye mid forehead jaw mouth'
}.items():
    OPTIONS[family+'.all'] = [(family+'.'+part, .65, '只对本区可见目标独立估计，替代通用量')
                              for part in parts.split()]

POLICY = (
    '逐项读 technical.scope、limit 和保护区。原片有效且可见才贡献权重。'
    '综合项先评估各 branches，按图选有帮助的子集，也可自拟新算法。'
    '主项 q 只在该项原测量上成立。每条分支的 q 见 targets，分别套用自己的单位、公式、条件和半径。'
    'gain 是可调的工程起点。负值反转该分支方向。skipIf 的条件由看图判断，命中时只跳过相应测量。'
    'targets 中 excludeSides 的画面侧已由明确局部控制覆盖。不同分支若作用于同一位置和同一量，'
    '只保留一个目标或按剩余差联合求解，不能叠加。all 类按局部分支替代通用量。'
    '自主确定可见度、目标差与保护净空。只采用一条线索时简述其他主要区域不动的依据。'
)


def reviewed(features):
    """Build from raw, calibrated measurements so options cannot cascade."""
    if REVIEW.keys() != features.keys() or not OPTIONS.keys() <= features.keys():
        raise ValueError('Portrait review and controls differ')
    result = {}
    for uid, feature in features.items():
        review = REVIEW[uid]
        base = feature['technical']
        tech = dict(base, scope=base['scope']+'。'+review['scope'], limit=review['limit'],
                    strength=base['strength']+'。限幅依据为'+review['limit'])
        if uid in SKIP:
            tech['skipIf'] = SKIP[uid]
        result[uid] = dict(feature, technical=tech)
    # Take the component snapshots before expanding any composite targets.
    raw = {k:f['technical'] for k,f in result.items()}
    for uid, options in OPTIONS.items():
        branches = []
        main = raw[uid]
        for other, gain, use in options:
            f = result[other]
            if not (0 < abs(gain) <= 1 and other != uid and other not in {b['id'] for b in branches}):
                raise ValueError(f'Invalid component {uid} / {other}')
            branches.append(dict(id=other, gain=gain, use=use, technical=raw[other], **{
                k:f[k] for k in ('unit','at100','measure','calibration','protect','when','label','ends')
                if k in f}))
        parts = [main]+[b['technical'] for b in branches]
        models = {m:sorted({i for p in parts for i in p['mediapipe'].get(m, [])})
                  for m in ('face','pose') if any(m in p['mediapipe'] for p in parts)}
        paths = sorted({key for p in parts for key in p.get('paths', [])})
        op = main['operation'] if all(p['operation']==main['operation'] for p in parts) else 'mixed'
        names = '、'.join(b['label'] for b in branches)
        result[uid]['technical'] = dict(main,
            operation=op, primaryOperation=main['operation'], branches=branches, mediapipe=models, paths=paths,
            locate=main['locate']+'。按各候选的 technical.locate 和实拍边界分别定位。',
            primaryMediapipe=main['mediapipe'],
            scope=REVIEW[uid]['scope']+'。可另选'+names+'，逐区看 branches.use 和该区 scope。原测量区为'+features[uid]['technical']['scope'],
            direction='原测量方向为'+main['direction']+'。其他方向见各分支，按证据选择，局部保护只约束该分支。',
            strength='原测量候选为'+main['strength']+'。其余各用自己的 q，不共用主项的幅度或单位。',
            lock='原测量锁定'+main['lock']+'。各分支另看 lock，用户保护区全局优先。',
            check=main['check']+'。复看整体风格与各区独立指标，单一指标达标不能替代整体判断。')
    return result


def targets(features, selections):
    """Per-branch signed reference; explicitly chosen controls own their side."""
    out = []
    for s in selections:
        tech = features[s['id']]['technical']
        if 'branches' not in tech:
            continue
        for branch in tech['branches']:
            exclude = set()
            for local in selections:
                if local['id'] == branch['id']:
                    exclude.update(('left','right') if local['side']=='both' else (local['side'],))
            sign = -1 if (s['q'] or 0)<0 else 1
            factor = sign * branch['gain'] * branch['at100']
            if branch['unit']=='%':
                factor /= 100
            q = None if s['strength'] is None else round(factor*s['strength']/100, 8)
            out.append(dict(index=s['index'], id=branch['id'], q=q, excludeSides=sorted(exclude)))
    return out
