"""Lossless PP3 edits for the controls we expose. RT evaluates every tool."""
from configparser import RawConfigParser, Error
from functools import lru_cache
from pathlib import Path
from io import StringIO
import json, math, re

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT/'.runtime/rawtherapee/app'
VERSION = '5.13'
NUMERIC = json.loads(Path(__file__).with_name('rt_controls.json').read_text(encoding='utf8'))
FLAGS = {
    'autoExposure': ('Exposure','Auto'), 'reconstruct': ('HLRecovery','Enabled'),
    'shadowEnabled': ('Shadows & Highlights','Enabled'), 'vibranceEnabled': ('Vibrance','Enabled'),
    'protectSkin': ('Vibrance','ProtectSkins'), 'captureSharpen': ('PostDemosaicSharpening','Enabled'),
    'sharpen': ('Sharpening','Enabled'), 'denoise': ('Directional Pyramid Denoising','Enabled'),
    'defringe': ('Defringing','Enabled'), 'dehaze': ('Dehaze','Enabled'),
    'rawCA': ('RAW','CA'), 'distortion': ('LensProfile','UseDistortion'),
    'vignetting': ('LensProfile','UseVignette'), 'lensCA': ('LensProfile','UseCA'),
    'monochrome': ('Black & White','Enabled'), 'hsvEnabled': ('HSV Equalizer','Enabled')
}
CHOICES = {
    'whiteBalance': ('White Balance','Setting',('Camera','Custom','autitcgreen','autold')),
    'lensMode': ('LensProfile','LcMode',('none','lfauto','lfmanual')),
    'reconstruction': ('HLRecovery','Method',('Coloropp','Color','Blend','Luminance','CIELab')),
    'demosaic': ('RAW Bayer','Method',('amaze','rcd','dcb','lmmse','igv','vng4','fast','eahd','hphd','ahd','amaze+vng4')),
    'curveMode': ('Exposure','CurveMode',('Standard','FilmLike','SatAndValueBlending','WeightedStd','Luminance','Perceptual')),
}
CURVES = {'curve':('Exposure','Curve'), 'redCurve':('RGB Curves','rCurve'),
          'greenCurve':('RGB Curves','gCurve'), 'blueCurve':('RGB Curves','bCurve'),
          'hueCurve':('HSV Equalizer','HCurve'), 'satCurve':('HSV Equalizer','SCurve'),
          'valueCurve':('HSV Equalizer','VCurve')}
PROFILES = {'standard':'Standard Film Curve - ISO Low', 'auto':'Auto-Matched Curve - ISO Low',
            'neutral':None, 'unclipped':'Unclipped', 'medium':'Standard Film Curve - ISO Medium',
            'high':'Standard Film Curve - ISO High'}
GROUPS = {'shadowEnabled':('shadows','highlights','radius'),
          'vibranceEnabled':('vibrance','saturated','protectSkin'),
          'sharpen':('sharpenAmount','sharpenRadius'), 'denoise':('lumaNoise','chromaNoise'),
          'dehaze':('dehazeAmount',), 'defringe':('defringeRadius',),
          'hsvEnabled':('hueCurve','satCurve','valueCurve')}
RAW_ONLY = {'rawCA','captureSharpen','demosaic','reconstruct','reconstruction'}

def parse(data):
    if isinstance(data, bytes): data=data.decode('utf-8-sig')
    if not isinstance(data,str) or len(data.encode())>2**20 or '\x00' in data:
        raise ValueError('PP3 必须是 1 MiB 内的 UTF-8 配方')
    cfg=RawConfigParser(delimiters=('=',),interpolation=None,empty_lines_in_values=False)
    cfg.optionxform=str
    cfg.SECTCRE=re.compile(r'\[(?P<header>[^\]]+)\]$')
    try: cfg.read_string(data.lstrip('\ufeff'))
    except Error as exc: raise ValueError('无效 PP3 配方') from exc
    if cfg.defaults(): raise ValueError('不支持 PP3 DEFAULT 段')
    return cfg

def put(cfg,section,key,value):
    if not cfg.has_section(section):cfg.add_section(section)
    cfg.set(section,key,str(value).lower() if type(value)==bool else str(value))

def encode(cfg):
    out=StringIO()
    cfg.write(out,space_around_delimiters=False)
    return out.getvalue().encode('utf8')

def validate_import(cfg):
    # The agent sends text, never a local path. Do not follow external resources.
    if not cfg.sections(): raise ValueError('空 PP3')
    read(cfg)
    for section in cfg:
        for key,val in cfg[section].items():
            if ('\\' in val or '/' in val or '\n' in val or 'file:' in val.lower()
                    or (val and key.lower() in ('clutfilename','darkframe','flatfieldfile','lcpfile'))
                    or (key=='InputProfile' and val not in ('','(none)','(embedded)','(camera)','(cameraICC)'))):
                raise ValueError('PP3 不接受外部文件，请使用内置配置')
            if key in ('DarkFrameAuto','FlatFieldAutoSelect') and val.lower()!='false':
                raise ValueError('请关闭外部校准文件自动选择')
    if any(cfg.getboolean(k,'Enabled',fallback=False) for k in ('Crop','Resize','Framing')):
        raise ValueError('PP3 裁剪、缩放或画框会改变画布，请先关闭')

def profile(name,raw=True):
    if name not in PROFILES:raise ValueError('未知的 RT 配置')
    filename=PROFILES[name]
    cfg=parse((HOME/'profiles'/(filename+'.pp3')).read_bytes() if filename else '')
    if not raw:
        put(cfg,'Color Management','InputProfile','(embedded)')
        put(cfg,'White Balance','Enabled',False)
    return cfg

def read(cfg):
    values={}
    for k,(section,key,lo,hi,step,default,*_) in NUMERIC.items():
        v=cfg.getfloat(section,key,fallback=default)
        if not math.isfinite(v):raise ValueError('无效显影参数')
        values[k]=int(v) if step==1 or k=='temperature' else v
    for k,(section,key) in FLAGS.items():
        values[k]=cfg.getboolean(section,key,fallback=k in ('distortion','vignetting'))
    for k,(section,key,options) in CHOICES.items():
        values[k]=cfg.get(section,key,fallback=options[0])
    if not cfg.getboolean('White Balance','Enabled',fallback=True):values['whiteBalance']='off'
    for k,(section,key) in CURVES.items():
        raw=cfg.get(section,key,fallback='0;').strip(';').split(';')
        values[k]=[float(n) for n in raw]
        if not all(math.isfinite(n) for n in values[k]):raise ValueError('无效曲线参数')
    return values

@lru_cache(maxsize=8)
def _saved_values(data):
    return read(parse(data))

def saved_values(data):
    # Each revision owns its mutable control arrays.
    return {k:(v.copy() if isinstance(v,list) else v) for k,v in _saved_values(data).items()}

def matches(data,settings):
    # The bytes have already passed the immutable recipe's digest check.
    return settings==_saved_values(data)

def apply(cfg,patch,raw=True):
    if not isinstance(patch,dict):raise ValueError('显影参数须为对象')
    changes=dict(patch)
    if not raw and RAW_ONLY.intersection(changes):raise ValueError('此参数仅可用于 RAW')
    for enabled,group in GROUPS.items():
        if any(k in changes for k in group):changes.setdefault(enabled,True)
    if 'temperature' in changes or 'green' in changes:changes.setdefault('whiteBalance','Custom')
    if 'exposure' in changes:changes.setdefault('autoExposure',False)
    if 'curve' in changes:put(cfg,'Exposure','HistogramMatching',False)
    if any(c in changes for c in ('redCurve','blueCurve','greenCurve')):put(cfg,'RGB Curves','Enabled',True)
    if 'vibrance' in changes or 'saturated' in changes:put(cfg,'Vibrance','PastSatTog',False)
    if 'chromaNoise' in changes:put(cfg,'Directional Pyramid Denoising','CMethod','MAN')
    if 'lumaNoise' in changes:put(cfg,'Directional Pyramid Denoising','LMethod','SLI')
    if any(k in changes for k in ('distortion','vignetting','lensCA')):
        changes.setdefault('lensMode','lfauto')
    for name,v in changes.items():
        if name in NUMERIC:
            section,key,lo,hi,step,*_=NUMERIC[name]
            if (type(v) not in (int,float) or not lo<=v<=hi or
                    ((step==1 or name=='temperature') and int(v)!=v)):
                raise ValueError(f'{name} 超出 RT 范围 {lo}–{hi}')
            if step==1 or name=='temperature':v=int(v)
            # Match the round-trip representation used by RT's GKeyFile.
            # Re-selecting a value can then hit the expanded PP3 cache even
            # when another slider was the last one changed.
            elif isinstance(v,float):v=format(v,'.17g')
        elif name in FLAGS:
            section,key=FLAGS[name]
            if type(v)!=bool:raise ValueError(name+' 需要布尔值')
        elif name in CHOICES:
            section,key,options=CHOICES[name]
            if name=='whiteBalance':
                put(cfg,section,'Enabled',v!='off')
                if v=='off':continue
            if v not in options:raise ValueError('不支持的 RT 选项 '+name)
        elif name in CURVES:
            section,key=CURVES[name]
            # RT diagonal spline / linear, or flat HSV control points with tangents.
            stride=4 if section=='HSV Equalizer' else 2
            if not (isinstance(v,list) and 1<=len(v)<=257 and
                    all(type(x) in (float,int) and 0<=x<=1 for x in v) and
                    (v==[0] or (v[0]==1 and len(v)>=1+2*stride and (len(v)-1)%stride==0 and
                      all(x<y for x,y in zip(v[1::stride],v[1+stride::stride]))))):
                raise ValueError('曲线需要按横坐标递增的 RT 归一化控制点')
            v='1;'+''.join(f'{n};' for n in v[1:]) if v[0] else '0;'
        else: raise ValueError('未知 RT 参数 '+str(name))
        put(cfg,section,key,v)
    # Output is a profiled interchange image. Never use OS/monitor settings here.
    put(cfg,'Color Management','OutputProfile','RTv4_Rec2020')
    return cfg
