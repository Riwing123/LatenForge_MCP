"""Run one independent, tool-free panel design turn. No user thread or project directory."""
import os,sys,tomllib,json,tempfile,shutil,subprocess
from typing import Literal
from pathlib import Path
from xml.etree import ElementTree as ET
from pydantic import Field
from .bridge import axes,Label,Base
from .media import ROOT
from .state import MAX_PORTRAIT_BLOCKS,PortraitWidget,parse_panel

class Pad(Base):
    x:str
    y:str
    label:Label
class Layout(Base):
    pads:list[Pad]=Field(default_factory=list,max_length=3)
    scenes:list[dict]=Field(default_factory=list,max_length=4)
    widgets:list[Literal['CompareView','MaskEditor','CropView','Histogram','WarpDifference','WarpEditor']]=Field(default_factory=list,max_length=6)
    portraits:list[PortraitWidget]=Field(default_factory=list,max_length=MAX_PORTRAIT_BLOCKS)
    sliders:list[str]=Field(default_factory=list,max_length=8)
    overlay:bool=False

def codex():
    explicit=os.getenv('PHOTOCORE_CODEX')
    if explicit:return explicit
    if sys.platform=='win32':
        try:
            p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                "(Get-AppxPackage -Name 'OpenAI.Codex' | Select-Object -First 1).InstallLocation"],
                capture_output=True,text=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
            cli=Path(p.stdout.strip())/'app/resources/codex.exe'
            if cli.is_absolute() and cli.is_file():return str(cli)
        except (OSError,subprocess.TimeoutExpired):pass
    return shutil.which('codex.exe') or shutil.which('codex') or 'codex'

def describe(d,job):
    # Allowlisted names and ranges only. No filenames, image bytes, mask or asset IDs.
    fields={k:v for k,v in axes(d).items() if '.pulls.' not in k and not k.startswith('points.')}
    labels={'warp.'+c['id']:c['label'] for c in (d['state'].get('warp') or {}).get('controls',[])}
    for b in d.get('ui',[]):
        k=b.get('bind','')
        if b['type'] in ('Slider','Portrait') and k.startswith('custom.') and k in fields:
            fields[k]=[b['min'],b['max'],b['step']]
            if b.get('label'):labels[k]=b['label']
    return dict(tool=job['tool'],brief=job.get('prompt','')[:450],fields=fields,labels=labels,
                points=len(d['state']['points']),language=job.get('lang','zh'))

def pad_scene(i,pad,fields):
    node=dict(x=0,y=0,label=pad.label.model_dump())
    for axis,field in [('x',pad.x),('y',pad.y)]:
        lo,hi,step=fields[field]
        scale=(216 if axis=='x' else -120)/(hi-lo)
        a=axis.upper()
        node.update({axis:12-scale*(lo if axis=='x' else hi),'b'+axis:field,'s'+axis:scale,
                     'min'+a:lo,'max'+a:hi,'step'+a:step})
    return dict(id='pad-'+str(i),viewBox=[0,0,240,144],label=pad.label.model_dump(),
                nodes=[dict(x=12,y=12),dict(x=228,y=132),node],
                shapes=[dict(kind='grid',points=[0,1],divisions=8,muted=True)])

def overlay_scene(points):
    nodes=[];shapes=[]
    for i,p in enumerate(points):
        k=f'points.{i}.'
        nodes.extend([dict(x=p['x'],y=p['y']),dict(x=p['x'],y=p['y'],bx=k+'dx',by=k+'dy',
                      label=dict(zh='锚点 '+str(i+1),en='Pin '+str(i+1)))])
        shapes.append(dict(kind='arrow',points=[2*i,2*i+1]))
    return dict(id='pins',overlay=True,label=dict(zh='照片锚点',en='On-image pins'),nodes=nodes,shapes=shapes)

def compile_panel(d,data):
    layout=Layout.model_validate(data)
    description=describe(d,{'tool':''})
    fields=description['fields']
    for p in layout.pads:
        if p.x==p.y or p.x not in fields or p.y not in fields:raise ValueError('Unknown pad axis')
    scenes=[pad_scene(i,p,fields) for i,p in enumerate(layout.pads)]
    scenes.extend(layout.scenes)
    if layout.overlay and d['state']['points']:scenes.append(overlay_scene(d['state']['points']))
    blocks=[]
    bound=set()
    for widget in layout.portraits:
        k=widget.bind
        if k not in fields or k.startswith('layers.'):raise ValueError('Unknown portrait binding')
        if k in bound:continue
        bound.add(k)
        attrs=widget.model_dump(exclude_none=True)
        if k.startswith('custom.') and k in description['labels']:attrs.setdefault('label',description['labels'][k])
        for attr,v in zip(('min','max','step'),fields[k]):attrs.setdefault(attr,v)
        if attrs['min']<fields[k][0] or attrs['max']>fields[k][1]:raise ValueError('Portrait outside field range')
        element=ET.Element('Portrait',{a:str(v) for a,v in attrs.items()})
        blocks.append(ET.tostring(element,encoding='unicode'))
    for k in layout.sliders:
        if k not in fields:raise ValueError('Unknown slider')
        if k.startswith('layers.') or k in bound:continue
        bound.add(k)
        lo,hi,step=fields[k]
        blocks.append(f'<Slider bind="{k}" min="{lo}" max="{hi}" step="{step}" />')
    widgets=dict.fromkeys(layout.widgets)
    if 'WarpEditor' in widgets and d['state'].get('warp') and not any(k.startswith('warp.') for k in bound):
        blocks.append('<WarpEditor />')
    if not scenes and not blocks:raise ValueError('No interactive controls')
    blocks.extend(f'<{k} />' for k in widgets if k!='WarpEditor')
    text='\n'.join(blocks)
    parse_panel(text,d['state'].get('custom'),d['state'].get('warp'))
    return dict(text=text,scenes=scenes)

def generate(desc):
    config=tomllib.loads((ROOT/'.codex/agents/panel_designer.toml').read_text(encoding='utf8'))
    prompt=config['developer_instructions']+'\nInput data:\n'+json.dumps(desc,ensure_ascii=False)
    with tempfile.TemporaryDirectory(prefix='lf-panel-') as directory:
        args=[codex(),'exec','--ephemeral','--skip-git-repo-check','--ignore-user-config','--sandbox','read-only',
              '--disable','shell_tool','--disable','apps','-c','project_doc_max_bytes=0','-c','web_search="disabled"',
              '-c','model_reasoning_effort="low"','--color','never','-']
        env={k:v for k,v in os.environ.items() if k.upper() in {
            'PATH','HOME','USERPROFILE','HOMEDRIVE','HOMEPATH','LOCALAPPDATA','APPDATA','SYSTEMROOT','WINDIR',
            'PROGRAMFILES','PROGRAMDATA','TEMP','TMP','CODEX_HOME','HTTPS_PROXY','HTTP_PROXY','NO_PROXY','LANG'}}
        result=subprocess.run(args,input=prompt,encoding='utf8',errors='replace',capture_output=True,
                              timeout=150,cwd=directory,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:
            if os.getenv('PHOTOCORE_DEBUG_CLI')=='1':print(result.stderr[-750:],file=sys.stderr)
            raise RuntimeError('Check local Codex CLI and login')
        return json.loads(result.stdout.strip())
