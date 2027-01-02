"""MediaPipe conventions for coding agents. No detection, rendering or I/O."""
import math

# Ordered contours, not sorted point sets. The two sides follow the same
# pairing as F33/263. Verify by projection before using an image-side request.
PATHS = {
    'oval': [[10,338,297,332,284,251,389,356,454,323,361,288,397,365,379,378,400,377,
              152,148,176,149,150,136,172,58,132,93,234,127,162,21,54,103,67,109,10]],
    'eye': [[33,7,163,144,145,153,154,155,133,173,157,158,159,160,161,246,33],
            [263,249,390,373,374,380,381,382,362,398,384,385,386,387,388,466,263]],
    'iris': [[469,470,471,472,469], [474,475,476,477,474]],
    'brow': [[107,66,105,63,70], [55,65,52,53,46], [336,296,334,293,300], [285,295,282,283,276]],
    'nose': [[168,6,197,195,5,4,1,19,94,2],
             [98,97,2,326,327,294,278,344,440,275,4,45,220,115,48,64,98]],
    'lip': [[61,185,40,39,37,0,267,269,270,409,291,375,321,405,314,17,84,181,91,146,61],
            [78,191,80,81,82,13,312,311,310,415,308,324,318,402,317,14,87,178,88,95,78]],
}

# These indices only define axes and scales. A landmark is not an exact tissue
# boundary. Do not substitute one person's skeleton for another person's face.
_FRAME = [33,133,362,263,234,454,172,397,2,152,61,291]
_TORSO = [11,12,23,24]


def context(features):
    """Include the requested topology once, even for independent left/right controls."""
    from .portrait_calibration import context as calibration_context
    features = list(features)
    entries = [f['technical'] for f in features]
    if not entries:
        return {}
    models = {key for t in entries for key in t['mediapipe']}
    paths = {key for t in entries for key in t.get('paths', ())}
    kinds = {t['operation'] for t in entries}
    kinds.update(b['technical']['operation'] for t in entries for b in t.get('branches', ()))
    kinds.update(t['primaryOperation'] for t in entries if 'primaryOperation' in t)
    info = dict(
        calibration=calibration_context(features),
        input='每种模型单独选人。pc_landmarks(kind=face 或 pose) 返回归一化点，乘正向原画布 [宽,高]。'
              'Studio.landmarks 默认已是全图像素。底图只返回二维坐标，已有形变需用当前图复核。'
              '斜杠分隔同类索引，如 F33/263 表示 F33 与 F263。按画面横坐标核实侧别，同侧点整体配对。'
              '点不可见、越界、缺失或尺度退化时改用可见边缘手动定位、减量或跳过，不补造隐藏结构。',
        units='q 为本项公式的有符号系数。第一端为负，第二端或单向增强为正。'
              'q=符号×at100×abs(value)/100，百分比单位再除100，度和Lab点数不再除。'
              '使用 selections.q 时不要再次换算或重复乘滑块。未指定强度时自行估计。'
              'qD 表示乘法，Δ 为相对本次调整前原位置或原数值的变化。公式仅给候选目标，按图自主校准。',
        support='scope 决定支撑域，lock 优先。可在核心到边界的过渡带取归一化距离 t∈[0,1]，'
                '以 1−t²(3−2t) 衰减。与有效区域相交，扣除保护区，避免羽化越界。'
                '按工具实际权重计算，只衰减一次。多个选择可共享掩膜并联合求解。'
                '可用 suggest 的 visibility∈[0,1] 与 remaining（同 q 单位的可用差绝对值），'
                'q有效=sign(q)·min(|q条件限幅|×visibility,remaining)，无可用差或不可见时为零。'
                '分支传 component=id，单侧传 side，使用对应的 basis 和 free_px。'
                '先以当前版本（含 axes 直调、手动点与原方案）核实目标，不重做已完成的量。',
    )
    if 'face' in models:
        info['face'] = dict(
            frame=_FRAME, paths={k: PATHS[k] for k in sorted(paths)},
            axes='F 是 face 的零基索引。U 为两眼中心连线朝画面右的单位向量，V=(−Uy,Ux) 朝下，'
                 '侧脸按可见中线另估。O 为本侧朝外的 ±U，N 为实拍外轮廓的单位外法线。',
            scales='D=F234/454 颧宽，J=F172/397 颌宽，取沿 U 的跨度。H=F2 至 F152 沿 V 的跨度。'
                   'E=本眼 F33 至 F133 或 F263 至 F362 的直线宽，L=F61 至 F291 唇宽，B=实眉中线弧长。'
                   '宽度、长度均以核实后的正向像素计算。')
        if paths:
            info['face']['topology'] = (
                'paths 按顺序连线，重复起点才闭合。eye 两环分别从 F33、F263 沿下睑起，'
                'brow 同序每侧上下两条，lip 先外后内，nose 先中轴后翼缘。虹膜环仅在对应索引存在时使用。')
    if 'pose' in models:
        info['pose'] = dict(
            frame=_TORSO,
            axes='P 是 pose 的零基索引。P11/12 肩，P13/14 肘，P15/16 腕，P23/24 髋，P25/26 膝，P27/28 踝。'
                 'S=实测肩端跨度，T=肩中点到髋中点距离。截面垂直于局部肢段轴，N 为实拍轮廓外法线。'
                 '骨架只定方向，宽度与关节外缘从原图取。多人时按头肩对应核实，不能假设 face 和 pose 序号相同。')
    if kinds & {'warp','mixed'}:
        info['motion'] = (
            '画布右、下为正。R(θ) 为画面顺时针旋转，三角函数用 θπ/180，I 为恒等矩阵。'
            '投影长度(A,B,v)=abs(dot(B−A,v))，v 为单位轴。unit 为向量归一化，零向量不移动。'
            'Δp 为目标前向位移。可用 pulls 或自定义场，稠密场在目标位置 y 填 y−源坐标，不能直接抄入源网格。'
            '用 pins、scope 或专用变换约束，随动区按所属器官整体变换。pins 与修形范围不限制已有手动变形。'
            '选区外、未选侧、邻人和遮挡前景零权重。检查折叠、拉丝和背景直线。')
    if kinds - {'warp'}:
        info['appearance'] = (
            'Δxy=0 的项只处理外观。b 为所选尺度亮度残差，Lab 色度另记 a*、b*。'
            '色差可取 Lab 两点欧氏距离，亮度反差用同一对区域的 L* 差。'
            '同光照、同白点、同分辨率取样，局部掩膜与实拍有效区域相交，扣除保护区后边缘软化。'
            '人脸或人体分割只做粗选，瞳孔、牙面、发根、瑕疵需由像素确认。')
    if 'texture' in kinds:
        info['texture'] = (
            '例如在 L* 层按实测纹宽选 0<σ1<σ2，以保边平滑差 b=Gσ1(L*)−Gσ2(L*) 提取目标频带。'
            '纹理强度可测 sqrt(mean(b²))，改动后仅叠加 b′−b。基线接近噪声时跳过。')
    return info


def anchor_pixels(guide, *, size, face=(), pose=(), normalized=False):
    """Map one matched person's landmarks to full-size pixels, without editing.

    Pass an agent guide or a lookup result. Missing points are omitted, never
    clipped to the frame or imputed. Callers choose whether a cue is reliable.
    """
    width, height = size
    if not all(math.isfinite(v) and v > 0 for v in size):
        raise ValueError('Expected a positive full-resolution canvas size')
    features = guide['features']
    entries = features.values() if isinstance(features, dict) else features
    required = {'face': set(), 'pose': set()}
    for f in entries:
        for kind, ids in f['technical']['mediapipe'].items():
            required[kind].update(ids)
    result = {}
    for kind, points in (('face', face), ('pose', pose)):
        if not required[kind]:
            continue
        model = guide['geometry'][kind]
        required[kind].update(model['frame'])
        for paths in model.get('paths', {}).values():
            for path in paths:
                required[kind].update(path)
        found, missing = {}, []
        for i in sorted(required[kind]):
            if i >= len(points) or points[i] is None or len(points[i]) < 2:
                missing.append(i)
                continue
            x, y = points[i][:2]
            if x is None or y is None or not (math.isfinite(x) and math.isfinite(y)):
                missing.append(i)
                continue
            if normalized:
                x, y = x*width, y*height
            if 0 <= x < width and 0 <= y < height:
                found[i] = (float(x), float(y))
            else:
                missing.append(i)
        result[kind] = dict(points=found, missing=missing)
    return result
