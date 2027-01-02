"""Tool decisions shared by the inspector and the photo agent. Never start models here."""
import sys
from importlib.util import find_spec
from . import compute, rawtherapee, inference, media, vision, icc


def inventory(*, direct_only=False):
    runtime = inference.status()
    sessions = runtime['sessions']
    ort_path = media.ROOT / '.runtime' / runtime['requested'] / 'onnxruntime/__init__.py'
    ort = bool(find_spec('onnxruntime') or ort_path.is_file())
    mp = bool(find_spec('mediapipe'))
    tools = []

    def tool(group, name, repo, purpose, *, when, needs, output, avoid, fallback,
             call='', loaded=False, missing=()):
        missing = [item for item in missing if item]
        status = 'loaded' if loaded else 'missing' if missing else 'installed'
        tools.append(dict(group=group, name=name, url='https://github.com/'+repo,
                          purpose=purpose, when=when, input=needs, output=output,
                          avoid=avoid, fallback=fallback, call=call, status=status,
                          missing=[] if loaded else missing))

    def absent(filename):
        try:
            path = vision.MODELS / filename
            return None if path.is_file() and path.stat().st_size else filename
        except OSError:
            return filename

    def onnx(*models):
        return dict(loaded=all('initMs' in sessions.get(m, {}) for m in models),
                    missing=[None if ort else 'ONNX Runtime', *(absent(m+'.onnx') for m in models)])

    def portrait(name, purpose, *files, **guide):
        tool('portrait', 'MediaPipe · '+name, 'google-ai-edge/mediapipe', purpose,
             missing=[None if mp else 'MediaPipe', *(absent(f) for f in files)], **guide)

    tool('repair', 'OpenCV · 局部修复', 'opencv/opencv', '从周边像素修复痘点、灰尘和细划痕',
         when='邻域有可延续的肤色、天空或墙面。电线沿走向分段，避开交叉轮廓。',
         needs='原尺寸画布坐标。spots 为 [x,y,半径] 列表，细线用 strokes 的 points 和 radius。先用 pc_view 试调同一 patch。',
         output='按笔触从下方合成图补像素，新增可调透明度的 16 位修复层，保留当前选区。',
         avoid='不自动识别瑕疵。大块缺失、睫毛或规则纹理易糊，勿整脸涂抹。',
         fallback='缩小半径，分开轮廓两侧。高频纹理从同图相邻区域仿制或写单图算法。',
         call='pc_edit · {"op":"edit","patch":{"heal":{"spots":[[320,240,5]],"opacity":0.9}}}',
         loaded=callable(getattr(media.cv, 'inpaint', None)), missing=['cv.inpaint'])
    tool('raw', 'RawTherapee', 'RawTherapee/RawTherapee', 'RAW 显影、全局光色、降噪、锐化和 Lensfun 镜头校正',
         when='全局调整可用 patch.develop，可与单图算法、局部蒙版、修形和图层自由组合。可直接试调。',
         needs='原片可读。pc_develop 查看参数、当前 PP3 与可用范围。profile 会重置整份 RT 配方。',
         output='返回共享显影参数和高精度底图。pc_view 可选 standard、neutral、unclipped、current，rect 查看原尺寸。',
         avoid='确认传感器过曝用 pc_raw；局部曝光和饱和度用蒙版及 tone.localEV、tone.localSat。',
         fallback='可按单张照片自主设计 Studio.install 算法。频繁调色可选 native_preview，见 docs/native-effects.md 和 examples/native_color.py。原有 Python render 仍可独立使用。',
         call='pc_edit · patch.develop 或 op=develop, settings；pc_export · pp3',
         missing=[] if rawtherapee.WORKER.is_file() else ['lf-rt-engine.exe'])
    cmm=icc.runtime_status()
    tool('color', 'Little CMS 2', 'mm2/Little-CMS', '转换 ICC，检查裁切、色域、色差与印刷分色',
         when='跨软件交付、宽色域或印刷校样，或需定位颜色异常、量化色带和新增裁切。',
         needs='选择目标 space 和 intent。取样用原尺寸坐标。印刷使用用户指定的 CMYK ICC。',
         output='校样预览、分通道直方图、转换色差、取样值和墨量。检查不改照片，导出按目标配置转换。',
         avoid='数值不能代替观感或实体校色。full=true 开销较高。只在已知错标时重新指定源 ICC。',
         fallback='先查局部或预览统计。没有目标印刷配置时使用带 ICC 的 RGB 交付，不猜测分色条件。',
         call='pc_profiles / pc_import_profile / pc_color / pc_sample / pc_view · source=proof / gamut / clipping / clipping8',
         **cmm)
    tool('raw', 'LibRaw', 'LibRaw/LibRaw', '检查传感器电平、直方图和高光溢出',
         when='判断 RAW 亮部是否真有细节可恢复，区分预览过亮和传感器饱和。',
         needs='RAW 原片。按需选择概况、直方图或溢出统计，取样才用 unpack。',
         output='只读传感器数据。clipping 返回各通道和拜耳 2×2 感光点组的部分、全部饱和计数。部分饱和可能仍有结构。整组饱和只能估算。坐标未经旋转。',
         avoid='无法改变曝光或恢复已饱和的数据。JPEG、PNG 无传感器读数。',
         fallback='检查 pc_view 的 base 和 current，再用显影或局部曝光压亮部。',
         call='pc_raw · mode=inspect / histogram / clipping / unpack', loaded=bool(media.rawpy.libraw_version))
    tool('mask', 'HQ-SAM', 'SysCV/sam-hq', '用提示点或选框提取特定主体',
         when='只选某个人、花朵或其他有明确边界的物体，也可据此保护主体。',
         needs='至少给一个点或选框。0–1 坐标，points 为 [x,y,1前景或0排除]，box 为 [左,上,右,下]。',
         output='更新当前蒙版。检查 mask 或 overlay，默认保留旧笔触，keep=false 可重建。',
         avoid='框只提示位置，不能当精确轮廓。模型不补像素，细线和透明边缘易漏选。',
         fallback='加排除点或手工增减笔触。粗轮廓正确后再考虑引导滤波或 ViTMatte。',
         call='pc_edit · op=segment, kind=hq, points / box', **onnx('encoder','decoder'))
    tool('mask', 'OpenCV · 引导滤波', 'opencv/opencv_contrib', '让已有选区轻微贴合明暗边界',
         when='轮廓基本正确，边缘略有锯齿、溢色或偏移，且前后景有亮度反差。',
         needs='非空当前蒙版和作为引导的底图。先用 overlay 核对位置。',
         output='沿图像亮度细化边缘，将当前选区合并为一张新蒙版。',
         avoid='不能找主体或修复缺失像素。同亮度边界和复杂发丝可能粘连。',
         fallback='主体错误先重选，局部用笔触修边，半透明过渡可用 ViTMatte。',
         call='pc_edit · op=refine', loaded=callable(getattr(getattr(media.cv, 'ximgproc', None), 'guidedFilter', None)),
         missing=['cv.ximgproc.guidedFilter'])
    tool('mask', 'ViTMatte', 'hustvl/ViTMatte', '细化发丝、绒毛和半透明边缘',
         when='已有正确粗选区，需估计前景与背景混合处的透明度。',
         needs='当前蒙版必须同时包含明确的前景内部和背景，模型据此建立待判定边缘。',
         output='保留确定区，预测边缘覆盖率，合并为新的 Alpha 蒙版。',
         avoid='不从空白蒙版找目标。极细小选区可能没有确定前景，不能用来去瑕。',
         fallback='先用 HQ-SAM 或笔触补齐粗选区。硬边优先引导滤波或路径。',
         call='pc_edit · op=matte', **onnx('matte'))
    portrait('人像分割', '区分人物、头发、身体、脸部、衣物和配饰', 'selfie.tflite',
             when='按类别选择人像区域做局部调色、皮肤保护或背景调整。',
             needs='指定一个类别。人物需清晰可见，检查旧笔触是否需要保留。',
             output='更新当前类别蒙版，可能同时包含多人。用 overlay 检查眼唇和衣物边缘。',
             avoid='不区分人物身份，也不检测痘点。脸部类别不能直接当作精确肤色范围。',
             fallback='单人用 HQ-SAM 指定对象，减去五官或其他人物。小瑕疵单独定位。',
             call='pc_edit · op=segment, kind=person / hair / body / face / clothes / accessories')
    portrait('人脸关键点', '定位五官和面部轮廓', 'face.task',
             when='需要对齐眼唇、保护器官或为用户指定的人脸设计局部修形。',
             needs='提供文档，按返回的人脸分组核对目标和左右方向。',
             output='只读显影底图的归一化点列。乘画布宽高转像素，已有形变时重新核对。',
             avoid='不产生蒙版、不识别痘点、不修改五官。侧脸、遮挡和小脸可能误检。',
             fallback='看原尺寸裁片手动定位，修形用 pc_design，去瑕用独立修复笔触。',
             call='pc_landmarks · kind=face')
    portrait('姿态关键点', '定位人体关节和肩胯轴线', 'pose.task', 'face.task',
             when='需要确定肩线、腰胯位置或体态方向，辅助局部比例调整。',
             needs='提供文档，核对人物、关节可见性及左右对应关系。',
             output='只读显影底图的分人归一化关节点。可转为画布像素用于形变和固定点。',
             avoid='骨架不等于身体边缘。多人重叠、宽松衣物和出画肢体易造成偏差。',
             fallback='从当前画面手动取点，用局部形变和背景固定点，检查 warp_diff。',
             call='pc_landmarks · kind=pose')

    if direct_only:
        return tools

    # Infrastructure is visible in the inspector, never offered as an agent call.
    tool('support', 'ONNX Runtime', 'microsoft/onnxruntime', '在本机执行分割与抠图模型',
         when='使用 HQ-SAM 或 ViTMatte 时自动调用。', needs='推理后端、匹配的模型权重和输入张量。',
         output='返回特征或覆盖率，由上层工具生成选区。', avoid='安装运行库不代表已有权重，不能直接执行修图。',
         fallback='用 pc_compute 检查推理状态。模型不可用时改用路径或笔触。',
         loaded=any('initMs' in s for s in sessions.values()), missing=[] if ort else ['onnxruntime'])
    tool('support', 'PyOpenCL', 'inducer/pyopencl', '加速调色、图层合成和蒙版计算',
         when='渲染器选择了可用的 OpenCL 设备和支持的运算。', needs='可用驱动、设备内存及受支持的像素操作。',
         output='返回计算后的像素或蒙版，工作台负责合成。', avoid='不负责语义分析，也不能加速任意 Python 算法。',
         fallback='检查 pc_compute 的计算后端。不可用时使用 CPU 路径。',
         loaded=compute.status()['backend']=='OpenCL', missing=[] if find_spec('pyopencl') else ['pyopencl'])
    tool('support', 'aggdraw', 'pytroll/aggdraw', '将闭合矢量路径绘制成蒙版',
         when='需要沿规则轮廓或建筑边缘精确勾选。', needs='画布像素坐标的闭合绝对路径，支持 M、L、C、Z。',
         output='抗锯齿覆盖率，作为增减选区的笔触。', avoid='不会自动识别物体，不解析完整 SVG 文件。',
         fallback='复杂自然边缘先分割，再用画笔修边。', loaded='aggdraw' in sys.modules,
         missing=[] if find_spec('aggdraw') else ['aggdraw'])
    tool('support', 'Pillow', 'python-pillow/Pillow', '读取嵌入配置、图像方向与常用图像编解码',
         when='读入常用位图、识别色彩标签或输出分享图。', needs='受支持的图片、色彩配置和导出参数。',
         output='解码像素或生成带指定配置的图像文件。', avoid='不能判断 RAW 过曝，也不负责主体识别。',
         fallback='传感器检查用 LibRaw，ICC 转换与校样用 Little CMS 2。', loaded='PIL' in sys.modules,
         missing=[] if find_spec('PIL') else ['Pillow'])
    tool('support', 'tifffile', 'cgohlke/tifffile', '读写和校验高位深 TIFF',
         when='导入显影结果或交付保留色阶的 TIFF。', needs='兼容的像素数组、位深和压缩选项。',
         output='TIFF 像素及文件信息，可核对尺寸和位深。', avoid='不保存工作台可编辑的调色配方或 PSD 图层。',
         fallback='分层交付选 PSD，显影配方选 PP3。', loaded='tifffile' in sys.modules,
         missing=[] if find_spec('tifffile') else ['tifffile'])
    return tools
