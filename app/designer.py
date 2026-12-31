"""Run one independent, tool-free panel design turn. No user thread or project directory."""
import os,sys,tomllib,json,tempfile,shutil,subprocess,re
from functools import lru_cache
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
    label:Label|None=None
class Layout(Base):
    pads:list[Pad]=Field(default_factory=list,max_length=3)
    scenes:list[dict]=Field(default_factory=list,max_length=4)
    widgets:list[Literal['CompareView','MaskEditor','CropView','Histogram','WarpDifference','WarpEditor']]=Field(default_factory=list,max_length=6)
    portraits:list[PortraitWidget]=Field(default_factory=list,max_length=MAX_PORTRAIT_BLOCKS)
    sliders:list[str]=Field(default_factory=list,max_length=8)
    overlay:bool=False
    suggestAfter:bool=False

def codex():
    explicit=os.getenv('PHOTOCORE_CODEX')
    if explicit:return explicit
    path=_find_codex()
    if os.path.isabs(path) and not Path(path).is_file():
        _find_codex.cache_clear()
        return _find_codex()
    return path

@lru_cache(maxsize=1)
def _find_codex():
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
    s=d['state']
    custom=s.get('custom')
    ranges=set()
    # A reduced layout must not erase the algorithm author's control definitions.
    original=parse_panel(s['panel'],custom,s.get('warp')) if custom else []
    for b in [*original,*d.get('ui',[])]:
        k=b.get('bind','')
        if b['type'] in ('Slider','Portrait') and k.startswith('custom.') and k in fields:
            fields[k]=[b['min'],b['max'],b['step']]
            ranges.add(k)
            if b.get('label'):labels[k]=b['label']
    # Never suggest the internal +/-100000 serialization limits as a useful slider.
    fields={k:v for k,v in fields.items() if not k.startswith('custom.') or k in ranges}
    desc=dict(tool=job['tool'],brief=job.get('prompt','')[:450],fields=fields,labels=labels,
              points=len(s['points']),language=job.get('lang','zh'))
    if custom:
        hints=custom.get('panelHints',{})
        guidance=dict(toneStage=custom.get('toneStage','before'),sensitiveTo=hints.get('sensitiveTo',[]),
                      controls={k:v for k,v in hints.get('controls',{}).items() if k in fields})
        # Don't flatten illustrated portrait panels or custom diagrams into basic sliders.
        if all(b['type'] in ('heading','Slider','CompareView','CropView','MaskEditor','Histogram')
               and (b['type']!='Slider' or b['bind'].startswith('custom.')) for b in original):
            guidance['widgets']=[b['type'] for b in original if b['type'] not in ('Slider','heading')]
        if d.get('panelReview'):guidance['trial']=d['panelReview']
        desc['algorithm']=guidance
    if not desc['brief'].strip() and job.get('layoutPreferences'):
        order={where:[k for k in keys if k in fields] for where,keys in job['layoutPreferences'].items()}
        if any(order.values()):desc['layoutPreferences']=order
    return desc

def field_aliases(desc):
    aliases={}
    tone_names={'ev':'曝光 Exposure','temp':'色温 Temperature','contrast':'对比度 Contrast',
                'sat':'饱和度 Saturation','highlights':'高光 Highlights','shadows':'阴影 Shadows',
                'tint':'色调 Tint','fade':'褪色 Fade','vignette':'暗角 Vignette'}
    for k in desc['fields']:
        names=[k,desc['labels'].get(k,'')]
        if k.startswith('tone.'):names+=tone_names.get(k[5:],'').split()
        for name in names:
            if name:aliases.setdefault(name.strip().casefold(),set()).add(k)
    return aliases

def layout_preferences(d,tool,instructions):
    """Keep explicit ordering of real controls only, never the user's prose."""
    aliases=None
    order={}
    for clause in re.split(r'[，,。；;！!\n]',instructions):
        clause=re.sub(r'^\s*(?:[-*+] |\d+\. )','',clause)
        match=re.fullmatch(
            r'(?:请)?(?:把|将|put |move )?(.{1,80}?)(?:滑块|控件| slider)?\s*'
            r'(?:放到|排在|放在|放|排|移到|排到|to the )?\s*'
            r'(最前面?|第一位?|置顶|优先|最后面?|末尾|置底|first|last|top|bottom)\.?',
            clause.strip().casefold())
        if not match:continue
        if aliases is None:
            aliases=field_aliases(describe(d,{'tool':tool}))
        keys=aliases.get(match[1].strip())
        if not keys or len(keys)!=1:continue
        key=next(iter(keys))
        if key.startswith('layers.'):continue
        order[key]='last' if match[2] in ('最后','最后面','末尾','置底','last','bottom') else 'first'
    return {where:[k for k,v in order.items() if v==where] for where in set(order.values())}

def named_layout(desc):
    """Exact field names: A + B creates a pad, commas separate controls.
    Ambiguous labels or free-form instructions always go to the designer.
    """
    brief=desc['brief']
    if not any(ch in brief for ch in '+＋,，'):return None
    aliases=field_aliases(desc)
    pads,sliders,used=[],[],set()
    for group in re.split('[,，]',brief):
        pair=[]
        for text in re.split('[+＋]',group):
            matches=aliases.get(text.strip().casefold())
            if not matches or len(matches)!=1 or used&matches:return None
            pair.extend(matches)
            used.update(matches)
        if len(pair)==2:pads.append(dict(x=pair[0],y=pair[1]))
        elif len(pair)==1 and not pair[0].startswith('layers.'):sliders.append(pair[0])
        else:return None
    if len(pads)>3 or len(sliders)>8:return None
    return dict(pads=pads,sliders=sliders)

def quick_layout(desc):
    """Use declared groups for a plain, unprompted panel. Specific requests stay creative."""
    if desc['brief'].strip():return named_layout(desc)
    if desc['tool'] not in ('智能面板','调色'):return None
    info=desc.get('algorithm',{})
    controls=info.get('controls',{})
    available={k for k in desc['fields'] if k.startswith(('custom.','warp.','layers.'))}
    if 'widgets' not in info or not 1<=len(controls)<=8 or set(controls)!=available or desc['points']:return None
    targets=list(dict.fromkeys(c['target'] for c in controls.values()))
    pending=[k for target in targets for k,c in controls.items() if c['target']==target]
    hints=desc.get('layoutPreferences',{})
    first=[k for k in hints.get('first',[]) if k in controls]
    last=[k for k in hints.get('last',[]) if k in controls]
    pending=first+[k for k in pending if k not in first and k not in last]+last
    ordered=[]
    while pending:
        ready=next((k for k in pending if not set(controls[k]['dependsOn']).difference(ordered)),None)
        if not ready:return None
        pending.remove(ready)
        ordered.append(ready)
    return dict(sliders=ordered,widgets=list(dict.fromkeys(info['widgets']+['CompareView'])))

def pad_scene(i,pad,fields):
    label=pad.label.model_dump() if pad.label else (
        dict(zh='光色',en='Light') if (pad.x,pad.y)==('tone.temp','tone.ev') else dict(zh='微调',en='Fine tune'))
    node=dict(x=0,y=0,label=label)
    for axis,field in [('x',pad.x),('y',pad.y)]:
        lo,hi,step=fields[field]
        scale=(216 if axis=='x' else -120)/(hi-lo)
        a=axis.upper()
        node.update({axis:12-scale*(lo if axis=='x' else hi),'b'+axis:field,'s'+axis:scale,
                     'min'+a:lo,'max'+a:hi,'step'+a:step})
    return dict(id='pad-'+str(i),viewBox=[0,0,240,144],label=label,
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
    for scene in layout.scenes:
        for node in scene.get('nodes',[]):
            for axis in 'xy':
                key=node.get('b'+axis)
                if not isinstance(key,str) or not key.startswith('custom.'):continue
                if key not in fields:raise ValueError('Unknown custom axis')
                lo,hi,step=fields[key]
                for name,val in zip(('min','max','step'),(lo,hi,step)):node.setdefault(name+axis.upper(),val)
                if node['min'+axis.upper()]<lo or node['max'+axis.upper()]>hi:raise ValueError('Axis outside control range')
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
    controls=description.get('algorithm',{}).get('controls',{})
    units={b['bind']:b['unit'] for b in parse_panel(d['state']['panel'],d['state'].get('custom'),d['state'].get('warp'))
           if b.get('bind') and b.get('unit')}
    last=None
    for k in layout.sliders:
        if k not in fields:raise ValueError('Unknown slider')
        if k.startswith('layers.') or k in bound:continue
        bound.add(k)
        lo,hi,step=fields[k]
        target=controls.get(k,{}).get('target')
        if target and target!=last:blocks.append('## '+target)
        last=target
        attrs=dict(bind=k,min=str(lo),max=str(hi),step=str(step))
        if k in description['labels']:attrs['label']=description['labels'][k]
        if k.startswith('custom.') and k in units:attrs['unit']=units[k]
        blocks.append(ET.tostring(ET.Element('Slider',attrs),encoding='unicode'))
    widgets=dict.fromkeys(layout.widgets)
    if 'WarpEditor' in widgets and d['state'].get('warp') and not any(k.startswith('warp.') for k in bound):
        blocks.append('<WarpEditor />')
    if not scenes and not blocks:raise ValueError('No interactive controls')
    blocks.extend(f'<{k} />' for k in widgets if k!='WarpEditor')
    text='\n'.join(blocks)
    parse_panel(text,d['state'].get('custom'),d['state'].get('warp'))
    result=dict(text=text,scenes=scenes)
    if layout.suggestAfter and description.get('algorithm',{}).get('toneStage')=='before':
        result['suggestAfter']=True
    return result

def generate(desc):
    config=tomllib.loads((ROOT/'.codex/agents/panel_designer.toml').read_text(encoding='utf8'))
    prompt=config['developer_instructions']+'\nInput data:\n'+json.dumps(desc,ensure_ascii=False,separators=(',',':'))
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
