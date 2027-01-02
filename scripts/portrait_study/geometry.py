"""Photo-specific support measurements. All distances are in original pixels."""
import cv2 as cv
import numpy as np

from app.portrait_geometry import PATHS


def length(v):
    return float(np.hypot(*v))


def unit(v):
    return v / max(.001, length(v))


def sides(p, a, b):
    return (length(p[a[0]] - p[a[1]]) + length(p[b[0]] - p[b[1]])) / 2


def span(mask, origin, direction, max_dist, labels):
    """Width of contiguous foreground through the seed. Reject clipped runs."""
    n = int(max_dist)
    if n < 3:
        return 0.
    points = np.rint(origin + np.arange(-n, n+1)[:,None] * unit(direction)).astype(int)
    x, y = points.T
    h,w = mask.shape
    valid = (x>=0)&(x<w)&(y>=0)&(y<h)
    inside = np.zeros(len(x), bool)
    inside[valid] = np.isin(mask[y[valid], x[valid]], labels)
    if not inside[n]:
        return 0.
    a = np.flatnonzero(~inside[:n])
    b = np.flatnonzero(~inside[n:])
    if not len(a) or not len(b) or not valid[a[-1]] or not valid[b[0]+n]:
        return 0.
    return float(n + b[0] - a[-1] - 1)


def profile(image, view, trial):
    # The two FRL profile series have a neutral background and a known facing side.
    # Use the visible outline even if MediaPipe could not find a frontal mesh.
    if 'right' in view:
        image = image[:, ::-1]
    h,w = image.shape[:2]
    crop = image[:, :w//2].astype(np.float32)
    bg = np.median(crop[:,:40], axis=1, keepdims=True)
    dist = np.abs(crop-bg).max(axis=2)
    def edge(level):
        row = cv.morphologyEx(np.uint8(dist > level), cv.MORPH_OPEN, np.ones((5,5),np.uint8))
        return cv.GaussianBlur(row.argmax(1).astype(np.float32)[:, None], (1,15), 3).ravel()
    x = edge(33)
    t = int(.435*h)
    tip = t + int(x[t:int(.62*h)].argmin())
    root = tip-185+int(x[tip-185:tip-78].argmax())
    base = tip+19+int(x[tip+19:tip+70].argmax())
    if (x[tip] < .12*w or x[tip] > .4*w or not 22 < x[root]-x[tip] < 130 or
            not 17 < x[base]-x[tip] < 130 or np.max(np.abs(np.diff(x[root:tip]))) > 5):
        return
    if np.percentile(np.abs(x[root:base]-edge(46)[root:base]), 90) > 6:
        return
    nose = length([tip-root, x[root]-x[tip]])
    mid = (root+tip)//2
    clearance = min(mid-root, tip-mid, x[root]-x[tip])
    trial.warp('nose.aquiline', nose, clearance, ('鼻根尖弦长',nose), '侧影鼻背中段至端点和可见突出量的较小值')
    # First sustained recession below the chin towards the neck.
    y = np.arange(base+105, min(base+300, h-22))
    steps = x[y+20]-x[y]
    if len(y) and steps.max() > 32:
        chin = y[steps.argmax()]+10
        H = chin-base
        trial.warp('face.profile', H, min(base-tip, (chin-base)/3), ('H',H), '侧影鼻尖至鼻底、下庭分段的较小值')


def face_geometry(trial, image, p, mask, frontal):
    """Only measurements with visible anchors. Never use a hidden-side diameter."""
    d = lambda a,b: length(p[a]-p[b])
    D,J,H,L = d(234,454), d(172,397), d(2,152), d(61,291)
    U = unit(p[263]-p[33])
    V = np.array([-U[1],U[0]])
    if V[1] < 0:
        U,V = -U,-V
    h,w = image.shape[:2]
    fw,jw,lh,lip = ('D',D),('J',J),('H',H),('L',L)
    warp = trial.warp
    # Visible eye only in a turned head. Compare measurements from the same side.
    eyes = [(33,133,159,145,105,52,107,70,468,61,127),
            (263,362,386,374,334,282,336,300,473,291,356)]
    o,i,u,b,a,c,k,e,iris,m,temple = max(eyes,key=lambda ids:d(*ids[:2]))
    E,G,Y = d(o,i),d(c,u),d(u,b)
    B,Z = d(k,e),d(a,c)
    if not (6 < E < .53*D and 1 < Y < E and 1 < G < 1.2*E and 1 < Z < .7*E):
        return
    outer = d(o,temple)
    inner = d(i,168)
    clearance = min(inner,outer,G)
    eye, brow = ('E',E), ('眉首尾弦长',B)
    warp('eye.size', E/2, clearance, eye, '眼眦至鼻根、颞侧及睑眉净距的最小值')
    warp('eye.height', Y/2, min(G,Y/2), eye, '上睑至眉缘与半眼高，双睑平分')
    warp('eye.vertical', E, min(G, d(b, m)*.35), eye, '眉下净距与睑颊过渡带')
    warp('eye.spacing', length((p[o]+p[i])/2-p[168]), min(inner,outer), eye, '眦至鼻根和颞侧的较短距离')
    warp('eye.lower_lid', Y, min(d(b,m)*.25,Y), eye, '下睑至口角上四分之一段与睑裂高度')
    r = np.median([d(iris,j) for j in range(iris+1,iris+5)])
    # Use the near rim, not the centre. Allow for landmark uncertainty on the
    # scale of the frontal templates, even on the better exposed side of a turn.
    outer_room = min(outer,d(o,iris)-r-.012*D)
    inner_room = min(inner,d(i,iris)-r-.012*D)
    warp('eye.width', E/2, min(inner_room,outer_room), eye, '双眦到最近虹膜缘的净距，留 0.012D 定位余量')
    warp('eye.tilt', E, min(d(o,e),outer_room,Y), eye, '外眦至虹膜近缘、眉尾、颞侧及睑裂高度，扣定位余量')
    warp('eye.inner', E, inner_room, eye, '内眦至鼻根或虹膜近缘，扣定位余量')
    warp('eye.outer', E, outer_room, eye, '外眦至颞侧或虹膜近缘，扣定位余量')
    # Require a measurable radial edge inside the iris. Never treat the ring as a pupil.
    if r >= 8 and Y > r:
        rr = np.arange(1,int(r))
        theta = np.arange(32)*np.pi/16
        pts = np.rint(p[iris]+np.column_stack((np.cos(theta),np.sin(theta)))[:,None,:]*rr[None,:,None]).astype(int)
        x,y = pts.T
        if x.min()>=0 and x.max()<w and y.min()>=0 and y.max()<h:
            curve = np.median(image[y,x].mean(axis=2),axis=1)
            start, stop = int(.2*r), int(.73*r)
            peak = np.argmax(np.diff(curve)[start:stop])+start
            pr = 1.5+peak
            if curve[peak+1]-curve[peak]>3 and curve[peak+1]-curve[0]>6 and pr < .5*Y:
                warp('eye.pupil', pr, min(r-pr,Y/2-pr), ('虹膜半径',r), '暗瞳候选边至可见睑缘或虹膜外环')
    arch = abs(np.cross(np.r_[unit(p[e]-p[k]),0],np.r_[p[a]-p[k],0])[2])
    warp('style.fresh', B, min(G,2*Z), brow, '眉峰到上睑及两倍眉厚')
    warp('brow.arched', B, min(d(a,10)*.45,G), brow, '眉峰至额上界和眼睑的可动段')
    warp('brow.willow', Z/2, min(Z/2,G), brow, '半眉厚与眉眼净距')
    warp('brow.balanced', max(arch, Z*.25), min(G,Z), brow, '眉峰偏弦距离作拟合残差代理，眉厚内过渡')
    warp('brow.straight', B, min(outer,d(e,o)), brow, '眉尾至外眦与颞侧距离')
    warp('brow.thickness', Z/2, min(Z,G)/2, brow, '实测眉厚和眉下余量的一半')
    warp('brow.vertical', G, min(G,Z), brow, '眉身厚度与眉眼净距')
    warp('brow.tilt', B, min(Z,d(e,o)), brow, '眉尾以一眉厚为限，避开外眦')
    warp('brow.peak', B, min(d(a,k),d(a,e),G), brow, '峰至首尾及睑缘可用距离')
    warp('brow.spacing', d(k,9), min(d(k,9),B/3), brow, '眉头至中线和眉身内三分之一')
    warp('brow.length', B, min(outer,d(e,o)), brow, '眉外侧至颞缘与眼尾距离')
    warp('lift.eye', E, min(d(o,e),outer)/2, eye, '眼尾与眉尾、颞缘之间的半带')
    chin = d(18,152)
    phil = d(2,0)
    mid = d(9,2)
    if not frontal:
        # Only visible vertical spans. Do not estimate bilateral widths or
        # infer the hidden jaw/eye from the better-exposed half of a turn.
        warp('ratio.middle',mid,min(phil,mid/2),fw,'鼻下至上唇和半中庭，眉间固定')
        warp('ratio.lower',H,chin+phil,lh,'人中和颏段的合计可用长度')
        warp('face.chin_length',chin,chin,lh,'颏沟至下缘实测纵向跨度')
        W = d(168,2)
        warp('nose.vertical',W,min(phil,W/2),fw,'鼻底至唇缘净距，保留人中')
        warp('nose.upturned',W,min(d(1,2),d(1,5)),fw,'鼻尖至鼻下、鼻背的净距')
        if min(d(61,0),d(0,291))>.32*max(d(61,0),d(0,291)):
            warp('mouth.vertical',H,min(phil,d(17,18)),lh,'人中与唇下沟的较小净距')
            warp('mouth.upper',d(0,13),min(d(0,13)-.013*D,phil),lip,'上唇红厚扣定位余量与人中净距')
            warp('mouth.lower',d(14,17),min(d(14,17)-.013*D,d(17,18)),lip,'下唇红厚扣定位余量与唇下沟净距')
        return
    jawgap = min(sides(p,(172,61),(397,291)),sides(p,(172,58),(397,288)))
    cheek = sides(p,(234,33),(454,263))
    gap = d(133,362)
    A = d(148,377)
    jaw = min(jawgap,d(176,152))
    warp('style.classic', D, min(cheek,jaw), fw, '颊外缘与颌角相邻折点的较短间距')
    warp('style.youthful', H, chin, lh, '唇颏沟至颏底可动段')
    warp('contour.taper_jaw', J, jawgap, jw, '颌角到邻段与同侧口角净距')
    warp('contour.balance_chin', H, min(chin,A), lh, '颏高与近颏底截面宽')
    warp('contour.cheeks', D/2, cheek, fw, '颧侧至外眦间距，两侧分摊总缩量')
    arc = p[PATHS['oval'][0][:-1]]
    resid = np.linalg.norm(arc-(np.roll(arc,1,0)+np.roll(arc,-1,0))/2,axis=1)
    warp('contour.soften', np.percentile(resid,90), np.median(np.linalg.norm(arc-np.roll(arc,1,0),axis=1)), fw, '邻段弦中点残差与采样弧间距')
    warp('ratio.middle', mid, min(phil,mid/2), fw, '鼻下至上唇和半中庭，眉间固定')
    warp('ratio.lower', H, chin+phil, lh, '人中和颏段的合计可用长度')
    warp('ratio.eye_gap', gap/2, min(inner,outer), eye, '双眼均分净距变化，避开鼻根与颞侧')
    # Find hair / crown on three parallel scans. A cropped crown is not measurable.
    rays = np.arange(int(D*.95))
    scans = np.rint(p[9]+np.array([-.05,0,.05])[:,None,None]*D*U-rays[None,:,None]*V).astype(int)
    lines, tops = [], []
    for pts in scans:
        xy = pts[(pts[:,0]>=0)&(pts[:,1]>=0)&(pts[:,0]<w)&(pts[:,1]<h)]
        ids = mask[xy[:,1],xy[:,0]]
        hair = np.flatnonzero(ids==1)
        if len(hair) and .12*D < hair[0] < .6*D:
            lines.append(hair[0])
            end = np.flatnonzero(ids[hair[0]:]==0)
            if len(end) and end[0]>.04*D:
                tops.append(end[0])
    if len(lines)>1:
        upper = float(np.median(lines))
        warp('ratio.upper', upper, min(upper*.3,d(9,10)), fw, '实测中央发根至眉间的三成')
        warp('face.hairline', upper, min(upper/2,d(9,10)), fw, '发际至眉间半距与额面可见段')
        warp('lift.forehead', upper, min(G,upper/2), fw, '眉上带到发际与眼睑的较短距离')
        if len(tops)>1:
            crown = np.median(tops)
            warp('ratio.crown',crown,crown,fw,'分割发顶与实测发根间距')
    head = span(mask, (p[127]+p[356])/2, U, D, [1,2,3,5])
    if head>D:
        edge = min(p[9,0],w-p[9,0])-head/2
        warp('face.hair_frame',head,min(edge,(head-d(127,356))/4),('头宽',head),'含发头宽与颞宽差的外半段')
        if len(tops)>1:
            warp('face.head_size',max(head/2,d(9,152)+upper+np.median(tops)),min(chin,edge),('头宽',head),'颈上连接至颏沟及画幅余量，颈侧作支点')
    warp('face.slim',D,min(cheek,jawgap),fw,'颊颌至邻近固定器官的可动宽')
    warp('face.size',max(D,d(10,152))/2,min(cheek,chin),fw,'外围过渡带取外眦至颧缘和颏高较小者')
    warp('face.width',D,cheek,fw,'外眦到颧缘可用宽')
    warp('face.smooth_curve',resid.max(),min(cheek,jaw),fw,'轮廓最大弦中点残差与最短过渡段')
    diff = [length((p[a]+p[b])/2-p[n]) for a,b,n in [(33,263,168),(61,291,13)]]
    warp('face.symmetry',max(diff),min(cheek,gap)*.35,fw,'成对点中点相对中线的偏差，邻器官间距的 35%')
    warp('face.temples',D,min(outer,d(127,234)),fw,'颞缘到外眼角与颧部转折')
    warp('face.cheekbones',D,min(cheek,d(234,132)),fw,'颧弓至外眦及颊缘下一转折')
    warp('face.jaw_width',J,jawgap,jw,'颌角到邻接轮廓和口角，单侧计量')
    warp('face.taper',J,min(chin,d(176,152)),jw,'颏旁弧到尖端和颏沟距离')
    warp('face.chin_length',chin,chin,lh,'颏沟至下缘实测纵向跨度')
    warp('face.chin_tip',A,min(chin*.5,d(148,152)),lh,'近颏尖截面到尖端的过渡距离')
    warp('face.vertical',d(9,152),min(d(9,10),chin),fw,'眉上净空与唇颏沟以下净空')
    warp('face.horizontal',D,min(outer,cheek),fw,'最外眼角到颞颊轮廓')
    warp('face.rotation',max(d(1,e),d(1,m)),min(outer,chin,G),fw,'鼻尖至最远旋转点与外围过渡带')
    W = d(168,2)
    ala = d(98,327)
    tip = d(220,440)
    warp('nose.upturned',W,min(d(1,2),d(1,5)),fw,'鼻尖至鼻下、鼻背的净距')
    warp('nose.size',max(ala,W)/2,min(inner,phil),fw,'内眦至鼻根与鼻下至唇峰净距')
    warp('nose.ala',ala,min(d(98,61),d(327,291),ala/3),fw,'翼侧至口角与鼻底外三分之一')
    warp('nose.bridge',d(193,417)/2,min(inner,d(6,5)),fw,'鼻梁旁双点为转折带代理，以内眦为界')
    warp('nose.vertical',W,min(phil,W/2),fw,'鼻底至唇缘净距，保留人中')
    warp('nose.tip',tip/2,min(d(1,2),d(4,5)),fw,'鼻尖至鼻底和鼻背转折')
    upper,lower = d(0,13), d(14,17)
    leeway = min(phil,d(17,18))
    corner = min(d(61,172), d(291,397), d(61,98), d(291,327))
    warp('lip.petal',max(upper,lower),min(leeway,d(37,267)/2),lip,'中央唇峰间半宽与上下净距')
    warp('lip.pout',max(upper,lower),min(leeway,L/6),lip,'中央三分之一的半宽与唇缘外余量')
    warp('lip.full',max(upper,lower),min(leeway,L/3),lip,'中央三分之二半宽和唇外净距')
    warp('lip.corners',L,min(corner,L/4),lip,'口角到鼻翼和口裂外四分之一段')
    warp('lip.plump',max(upper,lower),leeway,lip,'人中与唇下沟净距，小者约束两唇')
    warp('lip.narrow',L/2,min(L/4,corner),lip,'口角至外侧固定点和外四分之一段')
    warp('mouth.size',max(L,d(0,17))/2,min(corner,leeway),lip,'口角和上下唇外侧的净距')
    warp('mouth.width',L/2,corner,lip,'两端至鼻翼、颌角间距')
    warp('mouth.vertical',H,leeway,lh,'人中与唇下沟的较小净距')
    warp('mouth.expression',L,min(corner,d(61,37),d(291,267)),lip,'口角到唇峰或邻近鼻翼的过渡距离')
    warp('mouth.rotation',L/2,min(corner,leeway),lip,'半唇宽作转臂，上下缘最小净距')
    warp('mouth.smile',L,min(.325*L,corner),lip,'唇缝外段至口角，内侧 35% 保持')
    warp('mouth.cupid',upper/2,min(d(37,0),d(267,0),upper-.013*D),lip,'唇峰至中谷距离与上唇厚扣定位余量')
    warp('mouth.upper',upper,min(upper-.013*D,phil),lip,'上唇红厚扣定位余量与人中净距')
    warp('mouth.lower',lower,min(lower-.013*D,d(17,18)),lip,'下唇红厚扣定位余量与唇下沟净距')
    warp('lift.all',d(9,152),min(cheek,chin,corner),fw,'多区主锚至邻近固定线的较短净距')
    warp('lift.mid',mid,min(d(50,145),d(50,61)),fw,'颊峰至下睑和口角距离')
    warp('lift.jaw',H,jaw,jw,'颌缘至颏底、口角与邻段弧的余量')
    warp('lift.mouth',L,corner/2,lip,'口角外侧至固定邻区的半距')
