"""Run one independent, tool-free panel design turn. No user thread or project directory."""
import os,sys,tomllib,json,tempfile,shutil,subprocess
from typing import Literal
from pathlib import Path
from pydantic import Field
from .bridge import axes,Label,Base
from .media import ROOT

class Pad(Base):
    x:str
    y:str
    label:Label
class Layout(Base):
    pads:list[Pad]=Field(max_length=3)
    scenes:list[dict]=Field(default_factory=list,max_length=4)
    widgets:list[Literal['CompareView','MaskEditor','CropView','Histogram','WarpDifference']]=Field(default_factory=list,max_length=5)
    sliders:list[str]=Field(max_length=8)
    overlay:bool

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
    return dict(tool=job['tool'],brief=job.get('prompt','')[:450],fields=fields,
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
    fields=describe(d,{'tool':''})['fields']
    for p in layout.pads:
        if p.x==p.y or p.x not in fields or p.y not in fields:raise ValueError('Unknown pad axis')
    scenes=[pad_scene(i,p,fields) for i,p in enumerate(layout.pads)]
    scenes.extend(layout.scenes)
    if not scenes:raise ValueError('No interactive controls')
    if layout.overlay and d['state']['points']:scenes.append(overlay_scene(d['state']['points']))
    blocks=['<WarpEditor />'] if d['state'].get('warp') else []
    for k in dict.fromkeys(layout.sliders):
        if k not in fields:raise ValueError('Unknown slider')
        if k.startswith('layers.'):continue
        lo,hi,step=fields[k]
        blocks.append(f'<Slider bind="{k}" min="{lo}" max="{hi}" step="{step}" />')
    blocks.extend(f'<{k} />' for k in dict.fromkeys(layout.widgets))
    return dict(text='\n'.join(blocks),scenes=scenes)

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

def notify_thread(key,thread):
    import uuid
    target=str(uuid.UUID(thread))
    message=f'Latent Forge request {key}. Claim only this event with pc_next_event(key="{key}"). Use pc_apply_event with the original rev for a single edit and receipt, or pc_finish_event for an answer.'
    r=subprocess.run([codex(),'queue','--thread',target,'--message',message,'--resume'],
        capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return r.returncode==0
