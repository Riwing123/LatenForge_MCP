"""Local imaging capabilities. Inspect installed files and existing sessions only."""
import sys
from importlib.util import find_spec
from . import compute, darktable, inference, media, vision

# Entries with a call are directly usable by the photo agent. Infrastructure
# is useful in the inspector but should not be repeated on every photo read.
def inventory(*, direct_only=False):
    runtime = inference.status()
    sessions = runtime['sessions']
    ort_path = media.ROOT / '.runtime' / runtime['requested'] / 'onnxruntime/__init__.py'
    ort = bool(find_spec('onnxruntime') or ort_path.is_file())
    mp = bool(find_spec('mediapipe'))
    tools = []

    def tool(group, name, repo, purpose, *, call='', loaded=False, missing=()):
        missing = [item for item in missing if item]
        status = 'loaded' if loaded else 'missing' if missing else 'installed'
        tools.append(dict(group=group, name=name, url='https://github.com/'+repo,
                          purpose=purpose, call=call, status=status, missing=[] if loaded else missing))

    def absent(filename):
        try:
            path = vision.MODELS / filename
            return None if path.is_file() and path.stat().st_size else filename
        except OSError:
            return filename

    def onnx(name, repo, purpose, call, *models):
        tool('mask', name, repo, purpose, call=call,
             loaded=all('initMs' in sessions.get(m, {}) for m in models),
             missing=[None if ort else 'ONNX Runtime', *(absent(m+'.onnx') for m in models)])

    tool('raw', 'darktable', 'darktable-org/darktable', 'RAW 显影，应用 XMP 配方并生成 16 位底图',
         call='pc_edit · develop', missing=[] if darktable.EXE.is_file() else ['darktable-mcp.exe'])
    tool('raw', 'LibRaw', 'LibRaw/LibRaw', '读取传感器黑白电平、通道直方图和高光溢出',
         call='pc_raw · inspect / histogram / clipping', loaded=bool(media.rawpy.libraw_version))
    onnx('HQ-SAM', 'SysCV/sam-hq', '用前景点、排除点或选框建立主体蒙版',
         'pc_edit · segment / hq', 'encoder', 'decoder')
    onnx('ViTMatte', 'hustvl/ViTMatte', '在已有蒙版上细化发丝和半透明边缘',
         'pc_edit · matte', 'matte')

    # Pose detection uses the face detector for a second pass on small subjects.
    for label, purpose, call, files in (
        ('人像分割', '区分人物、发丝、身体、脸部、衣物和配饰',
         'pc_edit · segment / person, hair, body, face, clothes, accessories', ('selfie.tflite',)),
        ('人脸关键点', '定位五官及面部轮廓，辅助局部修形', 'pc_landmarks · face', ('face.task',)),
        ('姿态关键点', '定位人体关节，辅助体态和比例调整', 'pc_landmarks · pose', ('pose.task', 'face.task')),
    ):
        tool('portrait', 'MediaPipe · '+label, 'google-ai-edge/mediapipe', purpose, call=call,
             missing=[None if mp else 'MediaPipe', *(absent(f) for f in files)])

    if direct_only:
        return tools
    tool('support', 'ONNX Runtime', 'microsoft/onnxruntime', '在本机运行主体分割与抠图模型',
         loaded=any('initMs' in s for s in sessions.values()), missing=[] if ort else ['onnxruntime'])
    tool('support', 'PyOpenCL', 'inducer/pyopencl', '为调色、图层合成和蒙版提供 GPU 加速',
         loaded=compute.status()['backend']=='OpenCL', missing=[] if find_spec('pyopencl') else ['pyopencl'])
    for name, repo, purpose, module in (
        ('aggdraw', 'pytroll/aggdraw', '将矢量路径绘制成蒙版', 'aggdraw'),
        ('Pillow', 'python-pillow/Pillow', '处理 ICC 色彩配置和照片编解码', 'PIL'),
        ('tifffile', 'cgohlke/tifffile', '读写高位深 TIFF 图像', 'tifffile'),
    ):
        tool('support', name, repo, purpose, loaded=module in sys.modules,
             missing=[] if find_spec(module) else [name])
    return tools
