"""Read/write the same project as the local UI, via stdio MCP. Never execute code from panel markup."""
import base64
from mcp.server.mcpserver import MCPServer
from mcp.types import ImageContent
from photocore import Studio

m=MCPServer('PhotoCore',instructions=(
    'For an interactive Latent Forge photo edit in Codex, use pc_link, pc_open or pc_get for the selected photo. '
    'Before previewing or editing, call the host tool open_in_codex with the returned codexPanel object as its arguments '
    'to show the WebUI in the current thread on the right. Keep the #pc= fragment. Reuse this panel for the task. '
    'If the fragment is missing, pass the current CODEX_THREAD_ID as thread to pc_get and subsequent tools that support it. '
    'On a Latent Forge edit notification, immediately call pc_next_event with that exact key. Stop if empty. '
    'Inspect the selected photo and design the requested edit yourself. Do not run a native portrait preset. '
    'Follow the prompt first, then each portrait adjustment by group, label, direction, absolute value (0-100) '
    'and side (image left/right or both). Use preset only as a fallback for an empty portrait list. '
    'Use pc_apply_event to deliver the edit, tunable panel and receipt together, or pc_finish_event for failure. '
    'Build smart panels from real parameters of the delivered edit. Adjusting them previews the result directly. '
    'Skip this for metadata queries, quiet runs, or if codexPanel is absent. Never launch an external browser automatically. '
    'If the host tool is unavailable, share the local URL and continue. '
    'Use pc_docs then pc_get for existing documents. Write with base=rev. Use full-document pixel coordinates for strokes, '
    'normalized points for HQ-SAM. Do not overwrite a paused project. Choose tools freely, keep the original photo as the base, '
    'use ImageGen only for reference or local composites, and never deliver a fully generated image even after reimporting or retouching it.'
))
s=Studio()

def _opened(document):
    meta=document['meta']
    if 'codexPanel' not in document:return meta
    return dict(codexPanel=document['codexPanel'],**meta)

def _client(thread):
    return Studio(s.port,thread=thread) if thread else s

@m.tool()
def pc_connect(thread:str)->dict:
    """Manually bind standalone browser tabs only. Codex panels bind per conversation. Empty string disconnects standalone tabs."""
    return s.connect(thread)

@m.tool()
def pc_apply_event(id:str,lease:str,doc:str,rev:int,operation:dict,receipt:str='',thread:str='')->dict:
    """Commit one edit and receipt together at the claimed revision.
    For portrait geometry use operation={"op":"design","plan":plan,"panel":markup}, with enabled controls at actual value.
    Mixed edits can use {"op":"edit","patch":{"warp":plan,"tone":tone,"panel":markup}}.
    Bind markup to those controls. Do not edit the photo in a separate operation before applying the ticket."""
    d=_client(thread).apply_event(dict(id=id,lease=lease,doc=doc,rev=rev),operation,receipt)
    return dict(head=d['head'],rev=d['rev'])

@m.tool()
def pc_contexts(thread:str='')->list[dict]:
    """Recent visible clients in this conversation. Pass CODEX_THREAD_ID if MCP lacks it."""
    return _client(thread).contexts()

@m.tool()
def pc_next_event(kind:str='edit',key:str='',doc:str='',wait:int=0,thread:str='')->dict:
    """Claim only the notified key in this thread. Pass CODEX_THREAD_ID if the MCP process lacks it. Hand only brief to panel_designer for kind=panel."""
    return _client(thread).next_event(kind,key,doc,wait) or {}

@m.tool()
def pc_finish_event(id:str,lease:str,status:str='done',receipt:str='',panel:dict|None=None)->dict:
    """Return a receipt, renew a lease or submit a panel containing text and scenes. Never edits pixels."""
    return s.finish(dict(id=id,lease=lease),receipt,status,panel)

@m.tool()
def pc_canvas(doc:str,base:int,panel_rev:int,scenes:list[dict],text:str|None=None)->dict:
    """Publish declarative canvases in document pixels or a private viewBox. No image history entry."""
    d=s.get(doc)
    return s.edit(doc,base,'ui',scenes=scenes,text=d['panelText'] if text is None else text,panelRev=panel_rev)

@m.tool()
def pc_docs()->list[dict]:
    """Local document IDs, camera metadata and source dimensions."""
    return s.docs()
@m.tool()
def pc_catalog(query:str='',folder:str='',offset:int=0,limit:int=24)->dict:
    """Search locally indexed photo filenames, optionally by exact folder. No image decoding."""
    return s.catalog(q=query,folder=folder,offset=offset,limit=limit)
@m.tool()
def pc_open(source_id:str,thread:str='')->dict:
    """Open or reuse a catalog photo. For interactive edits pass codexPanel to open_in_codex once."""
    return _opened(_client(thread).open_source(source_id))
@m.tool()
def pc_link(path:str,thread:str='')->dict:
    """Open a local photo without indexing its directory. Reuses edits. Pass codexPanel to open_in_codex once for interactive edits."""
    from pathlib import Path
    if path.startswith(('\\\\','//')) or not Path(path).is_file():raise ValueError('本地图片路径无效')
    return _opened(_client(thread).link(path))
@m.tool()
def pc_progress(doc:str,title:str,status:str='running',completed:int|None=None,total:int|None=None,thread:str='')->dict:
    """Optional stage during long external work. Tools already update the UI. Use running/done/failed/cancelled and optional actual counts."""
    return _client(thread).progress(doc,title,status,completed,total)
@m.tool()
def pc_landmarks(doc:str,kind:str='face',thread:str='')->list:
    """Normalized face or pose coordinates on the developed base."""
    if kind not in ['face','pose']:raise ValueError('expected face or pose')
    return _client(thread).request('landmarks/'+doc+'?kind='+kind)
@m.tool()
def pc_get(doc:str,compact:bool=False,thread:str='')->dict:
    """Use codexPanel with open_in_codex for interactive edits. Pass current CODEX_THREAD_ID as thread if needed. compact=true omits paths but keeps revision, locks, dimensions and mask counts."""
    return _client(thread).get(doc,compact)
@m.tool(structured_output=False)
def pc_view(doc:str,source:str='current',rect:list[int]|None=None,edge:int=1280,head:int|None=None,patch:dict|None=None,preview_edge:int|None=None,thread:str='')->list[ImageContent]:
    """Source current, original, overlay, diff, warp_diff, mask or base. Trial via patch={"warp":plan} or {"values":{"yourId":0.4}}. rect=[x,y,w,h] returns full-resolution PNG up to 16 MP. For a smaller crop set preview_edge=512 (JPEG or 8-bit mask PNG)."""
    png=source=='mask' or (rect and preview_edge is None)
    data=_client(thread).view(doc,source=source,patch=patch,rect=rect,edge=edge,head=head,preview_edge=preview_edge,format='png' if png else 'jpg')
    return [ImageContent(type='image',data=base64.b64encode(data).decode(),mimeType='image/png' if png else 'image/jpeg')]
@m.tool()
def pc_design(doc:str,base:int,plan:dict,scope:str='free',panel:str|None=None)->dict:
    """Publish your own document-pixel warp and optional MDX panel in one revision, no preset needed.
    Example {"title":"My design","controls":[{"id":"a","label":"Left","value":0,"suggested":1,"min":-1,"max":1,"step":0.01,"pulls":[{"x":300,"y":300,"dx":6,"dy":0,"r":90,"ry":130,"angle":20,"power":3}]}],"pins":[{"name":"Protect","x":350,"y":270,"r":15,"core":0.8}]}.
    Each control may also drive fields [{asset,rect}] from pc_field. scope inside or outside freezes the active mask, free uses the supplied plan. Preview with pc_view first. Use pc_edit patch.values to tune or warpEnabled to bypass. <WarpEditor /> auto-added if panel omitted."""
    data=s.design(doc,base,plan,scope,panel)
    return {'rev':data['rev'],'head':data['head']}
@m.tool()
def pc_field(xy:list[list[list[float]]],rect:list[int])->dict:
    """Register a 2D [row][column][dx,dy] field over rect [x,y,width,height]. Supply coarse grids here or use Studio.field for large NumPy arrays. Full document pixel units."""
    return s.field(xy,rect)
@m.tool()
def pc_compute()->dict:
    """Actual device and most recent run time per GPU engine. Idle components have no measurements yet."""
    info=s.request('doctor')
    return {k:info[k] for k in ('compute','inference','develop')}
@m.tool()
def pc_raw(doc:str,mode:str='inspect')->dict:
    """LibRaw inspection, histogram, clipping, unpack. Native, unrotated sensor space."""
    if mode not in ('inspect','histogram','clipping','unpack'):raise ValueError('mode')
    return s.raw(doc,mode)
@m.tool()
def pc_edit(doc:str,base:int,operation:dict)->dict:
    """Commit from observed rev. Examples: {"op":"edit","patch":{"tone":{"ev":0.2}}}, {"op":"stroke","stroke":{"kind":"path","path":"M 1 1 L 50 2 L 80 80 Z"}}, {"op":"segment","kind":"hq","points":[[0.5,0.5,1]]}, {"op":"matte"}, {"op":"preset","kind":"jaw"}, {"op":"undo"}.
    Use {"op":"strokes","file":"..."} for a local .path or JSON stroke array, or pass strokes directly. {"op":"stroke","index":0,"stroke":{"opacity":0.6}} patches one existing stroke."""
    result=s.edit(doc,base,**operation)
    return {k:result[k] for k in ('rev','head','paused')}
@m.tool()
def pc_panel(doc:str,base:int,text:str,mode:str='append',old:str='')->dict:
    """Publish complete blocks using append, replace or patch. Put one per line.
    ## Heading, <Slider bind="tone.ev" label="曝光" min="-3" max="3" step=".05" />, <PointEditor />, <CropView />, <CompareView />, <MaskEditor />, <WarpEditor />, <WarpDifference />.
    <Portrait bind="warp.curve" category="face" section="脸型" label="调整下巴" /> renders one live slider if the plan has this channel.
    face (脸型/比例/面部/眼睛/鼻子/眉毛), mouth (嘴型), skin (肤质/肤色/祛瑕/祛纹/面部丰盈/面部提拉), body (一键身材/比例/局部).
    Use real bindings from the delivered edit. The user can fine-tune immediately without another Codex request."""
    result=s.edit(doc,base,'ui','智能面板',text=text,mode=mode,old=old)
    return {'rev':result['rev'],'head':result['head'],'panelRev':result['panelRev']}
@m.tool()
def pc_prepare(doc:str,base:int,rect:list[int]|None=None,padding:int=128)->dict:
    """Save an offline edit packet under the active project: PNG crop, grayscale selection and transparent edit mask. Never sends any data to a provider."""
    return s.prepare(doc,base,rect,padding)
@m.tool()
def pc_candidate(doc:str,base:int,path:str,rect:list[int],resize:bool=False)->dict:
    """Add a local PNG/JPEG/TIFF candidate in the active mask at the packet's original revision and rect. Opt in to resize with matching aspect."""
    from pathlib import Path
    if path.startswith(('\\\\','//')) or Path(path).suffix.lower() not in ('.png','.jpg','.jpeg','.tif','.tiff'):raise ValueError('本地图片路径无效')
    data=s.patch(doc,base,path,rect,resize=resize)
    return {'rev':data['rev'],'head':data['head']}
@m.tool()
def pc_export(doc:str,format:str='tif',head:int|None=None)->dict:
    """Export tif, png, jpg, alpha, cutout, or darktable XMP (xmp) into the local project. Unique output per call."""
    return s.export(doc,format,head)
if __name__=='__main__':m.run()
