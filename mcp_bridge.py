"""Read/write the same project as the local UI, via stdio MCP. Never execute code from panel markup."""
import base64,json
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ImageContent
from photocore import ROOT, Studio

# Keep the MCP bootstrap identical to the workspace protocol. Project-specific
# Markdown arrives only with a selected document or a claimed edit.
m=MCPServer('PhotoCore',instructions=(ROOT/'AGENTS.md').read_text(encoding='utf8'))
s=Studio()

def _opened(document):
    return {**document['meta'],**{k:document[k] for k in ('codexPanel','photoGuidance') if k in document}}

def _client(thread):
    return Studio(s.port,thread=thread) if thread else s

@m.tool()
def pc_connect(thread:str)->dict:
    """Manually bind standalone browser tabs only. Codex panels bind per conversation. Empty string disconnects standalone tabs."""
    return s.connect(thread)

@m.tool()
def pc_apply_event(id:str,lease:str,doc:str,rev:int,operation:dict,receipt:str='',thread:str='')->dict:
    """Commit one edit and receipt together at the claimed revision.
    Choose tools autonomously using the claimed photoGuidance.toolPolicy and tools. For ordinary blemishes preview patch.heal and submit that same patch here.
    For portrait geometry use operation={"op":"design","plan":plan,"panel":markup}, with enabled controls at actual value.
    Mixed edits can use {"op":"edit","patch":{"warp":plan,"develop":{"exposure":0.3},"panel":markup}}.
    Bind markup to those controls. Do not edit the photo in a separate operation before applying the ticket."""
    d=_client(thread).apply_event(dict(id=id,lease=lease,doc=doc,rev=rev),operation,receipt)
    return dict(head=d['head'],rev=d['rev'])

@m.tool()
def pc_contexts(thread:str='')->list[dict]:
    """Recent visible clients in this conversation. Pass CODEX_THREAD_ID if MCP lacks it."""
    return _client(thread).contexts()

@m.tool()
def pc_next_event(kind:str='edit',key:str='',doc:str='',wait:int=0,thread:str='')->dict:
    """Claim only the notified key in this thread. Pass CODEX_THREAD_ID if the MCP process lacks it.
    Use photoGuidance.portraitGuide when present. Its geometry, features[id].technical,
    calibration and selections[].q describe individual measurements. In v4 evaluate optional
    technical.branches with their own targets, skipIf and bounds. Preserve existing state.axes.
    Read portraitContext.baseline first. Refine applied selections without reapplying
    them. For mode=free, use the original text, photo, aesthetics and optional references
    to choose the plan and algorithm. References are not additional requests.
    Hand only brief to panel_designer for kind=panel."""
    return _client(thread).next_event(kind,key,doc,wait) or {}

@m.tool()
def pc_portrait_features(query:str='')->dict:
    """Look up portrait technical guidance without opening a photo. Use an exact ID, Chinese group or label.
    Includes MediaPipe indices, calibrated scope, optional style branches, protections and visual checks.
    Design the method per photo. Condition adjustments are optional and never multiply together.
    Empty query lists IDs. For a claimed edit prefer the included snapshot."""
    from app.portrait import lookup
    return lookup(query)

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
def pc_get_aesthetics()->dict:
    """Read the studio's aesthetic preferences and numbered examples for managing preferences.
    No photo is needed. For queued edits use only the claimed photoGuidance snapshot."""
    return s.aesthetics()

@m.tool()
def pc_set_aesthetics(revision:int,text:str|None=None,references:list[dict]|None=None)->dict:
    """Only on explicit request to save visual preferences. First call pc_get_aesthetics.
    Omit unchanged fields. Text is up to 4000 characters. If changing the index send the
    complete list (up to 50), retain existing ids and omit id on new {address,note} entries.
    Use absolute local image paths or HTTP(S) URLs. No images are opened or downloaded.
    Empty text or [] clears that field. On conflict re-read before merging."""
    try:
        return s.save_aesthetics(revision,text=text,references=references)
    except ValueError as exc:
        # Return the reason without echoing FastAPI's input (private text and URLs).
        try:
            error=json.loads(str(exc))
            reason=error.get('error') or error['detail'][0]['msg']
        except (ValueError,KeyError,IndexError,TypeError,AttributeError):
            reason='无法保存审美偏好，请读取最新版本并检查例图地址'
        raise ToolError(reason) from None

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
def pc_view(doc:str,source:str='current',rect:list[int]|None=None,edge:int=1280,head:int|None=None,patch:dict|None=None,preview_edge:int|None=None,thread:str='',space:str='srgb',intent:str='perceptual',bpc:bool=True,canvas:str='srgb',paper:bool=False,dither:bool=False)->list[ImageContent]:
    """Source current (finished edit), standard (initial RT render), neutral (minimal processing), unclipped (dynamic range), original, overlay, diff, warp_diff, mask, base, clipping, clipping8 (before JPEG compression), gamut or proof (choose space, intent and bpc). canvas is srgb or display-p3. Set paper=True on a CMYK proof to simulate paper white and ink black. Trial RT, algorithms and local tools together via patch={"develop":{"exposure":0.4},"warp":plan}, {"values":{"yourId":0.4}} or {"heal":{"spots":[[x,y,radius]]}} in full canvas pixels. rect=[x,y,w,h] returns full-resolution PNG up to 16 MP. For a smaller crop set preview_edge=512 (JPEG or 8-bit mask PNG)."""
    png=source in ('mask','gamut','clipping','clipping8') or (rect and preview_edge is None)
    data=_client(thread).view(doc,source=source,space=space,intent=intent,bpc=bpc,canvas=canvas,paper=paper,dither=dither,patch=patch,rect=rect,edge=edge,head=head,preview_edge=preview_edge,format='png' if png else 'jpg')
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
    """Device status, GPU timings and custom Python worker usage since startup."""
    info=s.request('doctor')
    return {k:info[k] for k in ('compute','inference','develop','custom','color') if k in info}
@m.tool()
def pc_color(doc:str,space:str='srgb',intent:str='perceptual',full:bool=False,head:int|None=None,patch:dict|None=None,thread:str='',bpc:bool=True,dither:bool=False)->dict:
    """Optional, read-only colour analysis for a revision or trial edit. Counts include new clipping vs a neutral base, 8-bit endpoints and sampled output ΔE00. CMYK has four ink histograms and peak ink coverage, with clipping measured on the sRGB proof. A 1200px proxy by default; full=True for final checks. For spatial checks use pc_view with source clipping or gamut."""
    return _client(thread).color(doc,space=space,intent=intent,full=full,head=head,patch=patch,bpc=bpc,dither=dither)
@m.tool()
def pc_sample(doc:str,x:int,y:int,radius:int=2,space:str='srgb',intent:str='perceptual',bpc:bool=True,paper:bool=False,head:int|None=None,thread:str='')->dict:
    """Sample a native pixel or square (radius 0..10) without warning overlays. Reports target channels, D50 Lab, and output delta E."""
    return _client(thread).sample(doc,x,y,radius=radius,space=space,intent=intent,bpc=bpc,paper=paper,head=head)
@m.tool()
def pc_profiles()->dict:
    """List the available RGB and CMYK print output/proof ICC identifiers."""
    return s.profiles()
@m.tool()
def pc_import_profile(path:str)->dict:
    """Import a user-selected local .icc or .icm RGB or CMYK print profile into the project."""
    return s.import_profile(path)
@m.tool()
def pc_develop(doc:str,full:bool=False,thread:str='')->dict:
    """Read the shared RawTherapee 5.13 controls, ranges, choices and active settings. full=True also returns the complete PP3 for advanced edits."""
    return _client(thread).develop(doc,full)

@m.tool()
def pc_raw(doc:str,mode:str='inspect',query:str='',profile:str='')->dict:
    """Use optics to inspect lens metadata and requested RT Lensfun settings. LibRaw inspection, histogram, clipping, unpack. Native, unrotated sensor space. Clipping includes per-channel samples and partial/full counts in complete 2x2 Bayer cells when supported."""
    if mode not in ('inspect','histogram','clipping','unpack','optics'):raise ValueError('mode')
    return s.raw(doc,mode,query=query,profile=profile) if mode=='optics' else s.raw(doc,mode)
@m.tool()
def pc_edit(doc:str,base:int,operation:dict)->dict:
    """Commit from observed rev. Examples: {"op":"edit","patch":{"develop":{"exposure":0.2}}}, {"op":"stroke","stroke":{"kind":"path","path":"M 1 1 L 50 2 L 80 80 Z"}}, {"op":"segment","kind":"hq","points":[[0.5,0.5,1]]}, {"op":"matte"}, {"op":"preset","kind":"jaw"}, {"op":"undo"}.
    Read pc_develop for editable RT controls. patch.develop accepts exposure in EV, temperature in K, highlights/shadows 0..100, vibrance, flags, curves, a named profile (resets RT) or pp3 text. RT runs before all custom edits. Lens geometry changes require a mask check. Combine develop, tone.localEV/localSat with mask, params, warp, points, panel, heal or layers in a single patch. Use assign_profile for mis-tagged RGB. The agent may freely choose a one-image algorithm with Studio.install.
    Blemishes, dust or scratches: preview patch={"heal":{"spots":[[x,y,r]],"strokes":[{"points":[[x1,y1],[x2,y2]],"radius":2}]}} via pc_view, then commit op=edit. Use spots or strokes in full document pixels (radius 1–96). Independent repair layer, no active mask required. Prefer local cleanup when source pixels suffice.
    Use {"op":"strokes","file":"..."} for a local .path or JSON stroke array, or pass strokes directly. {"op":"stroke","index":0,"stroke":{"opacity":0.6}} patches one existing stroke."""
    result=s.edit(doc,base,**operation)
    return {k:result[k] for k in ('rev','head','paused')}
@m.tool()
def pc_panel_review(doc:str,base:int)->dict:
    """Read a local panel diagnostic at this revision. No edit or model call.
    For a custom operation, review suggested order before choosing patch={"toneStage":"after"}.
    Old and unannotated operations keep the original "before" order."""
    return s.panel_review(doc,base)

@m.tool()
def pc_panel(doc:str,base:int,text:str,mode:str='append',old:str='')->dict:
    """Publish complete blocks using append, replace or patch. Put one per line.
    ## Heading, <Slider bind="develop.exposure" label="曝光" min="-3" max="3" step=".05" />, <PointEditor />, <CropView />, <CompareView />, <MaskEditor />, <WarpEditor />, <WarpDifference />.
    <Portrait bind="warp.curve" category="face" section="脸型" label="调整下巴" /> renders one live slider if the plan has this channel.
    face (脸型/比例/面部/眼睛/鼻子/眉毛), mouth (嘴型), skin (肤质/肤色/祛瑕/祛纹/面部丰盈/面部提拉), body (一键身材/比例/局部).
    Use real bindings from the delivered edit. The user can fine-tune immediately without another Codex request."""
    result=s.edit(doc,base,'ui','智能面板',text=text,mode=mode,old=old)
    return {'rev':result['rev'],'head':result['head'],'panelRev':result['panelRev']}
@m.tool()
def pc_prepare(doc:str,base:int,rect:list[int]|None=None,padding:int=128)->dict:
    """Save an offline PNG crop and masks without sending data. Choose local or generative compositing per photoGuidance.toolPolicy. Prefer patch.heal or local sampling for routine cleanup."""
    return s.prepare(doc,base,rect,padding)
@m.tool()
def pc_candidate(doc:str,base:int,path:str,rect:list[int],resize:bool=False)->dict:
    """Composite a local PNG/JPEG/TIFF within the active mask at the packet's revision and rect. No full-image replacement. Check photoGuidance.toolPolicy before using generated content. Opt in to resize with matching aspect."""
    from pathlib import Path
    if path.startswith(('\\\\','//')) or Path(path).suffix.lower() not in ('.png','.jpg','.jpeg','.tif','.tiff'):raise ValueError('本地图片路径无效')
    data=s.patch(doc,base,path,rect,resize=resize)
    return {'rev':data['rev'],'head':data['head']}
@m.tool()
def pc_export(doc:str,format:str='tif',head:int|None=None,options:dict|None=None)->dict:
    """Export tif, psd, png, jpg, webp, alpha, cutout or pp3 (RT settings only). Image options include name, width, height, resample, ppi, depth, space (srgb, display-p3, adobe-rgb, prophoto-rgb, linear-rec2020 or pc_profiles ID), intent, bpc, embedProfile, dither (8-bit RGB only), quality, progressive, subsample, pngCompression, lossless, zip, layers, includeOriginal. CMYK print profiles require 8- or 16-bit TIFF. scene=true exports the developed RT base without LF edits as 32-bit linear-rec2020 TIFF. Never overwrites."""
    return s.export(doc,format,head,options)
if __name__=='__main__':m.run()
