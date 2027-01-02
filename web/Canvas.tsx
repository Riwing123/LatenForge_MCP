import {tr} from './i18n'
import {CanvasSpace,Proof,text as ct,spaceNames} from './ColorSpace'
import React,{useState,useEffect,useRef,useLayoutEffect} from 'react'
import {Guides,Region} from './Warp'
import {api,request,Doc,Point,Act,Tool,Stroke} from './api'
import type {Frame} from './Activity'
import {Minus,Plus,Scan,Columns2,Hand,MoveDiagonal,Eye,Undo2} from 'lucide-react'
type Mode='add'|'subtract'|'hq'|'exclude'|'pan'|'warp'
type XY=[number,number]
export type Prompts=[number,number,number][]
type Props={proof:Proof,onSample:(point:XY)=>void,canvas:CanvasSpace,renderScenes:(scale:number)=>React.ReactNode,vectors:boolean,warpDiff:boolean,region:Region|null,doc:Doc,act:Act,tool:Tool,mode:Mode,overlay:boolean,size:number,showDiff:boolean,selected:number,select:(i:number)=>void,prompts:Prompts,setPrompts:(p:Prompts)=>void,focus:number,compare:boolean,setCompare:(b:boolean)=>void,buttons:number,report:(e:string)=>void,hist:(a:number[])=>void,busy:boolean,patch:any}
const clamp=(n:number,l:number,h:number)=>Math.max(l,Math.min(h,n))
// Browser-only feedback between RT frames. Apply just the outstanding delta
// to the last native image. Never draw it into a bitmap, histogram or recipe.
type Settings=Record<string,any>
function displayFilter(from:Settings,to:Settings){
  const delta=(key:string)=>(to[key]??0)-(from[key]??0)
  const ev=delta('exposure'),light=delta('brightness'),contrast=delta('contrast'),sat=delta('saturation')
  if(!ev&&!light&&!contrast&&!sat)return
  const filters=[]
  if(ev||light)filters.push('brightness('+2**((ev+light/100)/2.2)+')')
  if(contrast)filters.push('contrast('+Math.max(0,1+contrast/100)+')')
  if(sat)filters.push('saturate('+Math.max(0,1+sat/100)+')')
  return filters.join(' ')
}
// Match the edited frame at the same geometry and precision. Clip overlays
// use the unmarked proof. Gamut overlays are painted over the sRGB edit.
function unmarked(req:Record<string,any>){
 const {head,edge,rect,patch,space,intent,bpc}=req
 const controls=req.source.startsWith('clipping')?{source:'proof',space,intent,bpc}:{source:'current'}
 return {head,edge,rect,patch,...controls,canvas:req.source==='proof'?req.canvas:'srgb',format:'png'}
}

export function Canvas({reference,proof,onSample,canvas,frame,renderScenes,vectors,warpDiff,region,doc,act,tool,mode,overlay,size,showDiff,selected,select,prompts,setPrompts,focus,compare,setCompare,buttons,report,hist,busy,patch}:Props&{frame?:Frame,reference:string}){
 const {w,h,id}=doc.meta
 const el=useRef<HTMLDivElement>(null), img=useRef<HTMLImageElement>(null)
 const raster=useRef<HTMLCanvasElement>(null),lastHistogram=useRef(0)
 const [hasRaster,setHasRaster]=useState(false)
 const [area,A]=useState([0,0]),[zoom,Z]=useState(1),[pan,B]=useState<XY>([0,0]),[cut,C]=useState(50)
 const [url,U]=useState(''),[orig,O]=useState(''),[tile,T]=useState<any>(null),[line,L]=useState<XY[]>([]),[preview,P]=useState(false)
 const [provisional,V]=useState<Point[]|null>(null),drag=useRef<any>(null)
 const pts:Point[]=provisional||patch.points||doc.state.points
 const fit=Math.max(.001,Math.min((area[0]-24)/w,(area[1]-24)/h)),scale=fit*zoom
 const width=w*scale,height=h*scale,left=(area[0]-width)/2+pan[0],top=(area[1]-height)/2+pan[1]
 // Keep the split handle over the visible photo when the user pans at 1:1.
 const x0=clamp(-left,0,width),x1=clamp(area[0]-left,0,width)
 const splitX=x0+(x1-x0)*cut/100, split=100*splitX/width
 const splitY=(clamp(-top,0,height)+clamp(area[1]-top,0,height))/2
 const plan=patch.warp||doc.state.warp
 const source=reference||(warpDiff?'warp_diff':showDiff?'diff':overlay?'overlay':proof.source)
 const proofing=source!=='current'&&source===proof.source
 const paired=proofing&&compare
 const pending=!!doc.state.rt.pending
 const previewable=source==='current'||source==='overlay'
 const fastRT=doc.rtPreview&&previewable
 const localDrag=!!(patch.tone||patch.params||patch.mask||patch.layers||patch.look||patch.warp||patch.points||patch.axes)
 const draftRT=fastRT&&(pending||!!patch.develop)
 const quick=draftRT||(previewable&&localDrag&&!pending&&!patch.develop)
 const moving=!!patch.develop||localDrag
 const [shown,setShown]=useState<Settings|null>(null)
 const settings={...doc.state.develop,...patch.develop}
 const filter=shown&&source==='current'&&!frame&&!compare&&!doc.state.protection&&!doc.rtError&&
   (patch.develop||pending)?displayFilter(shown,settings):undefined
 const [clean,setClean]=useState('')
 const before=paired?clean:orig
 const beforeName=paired?(source.startsWith('clipping')?ct('无标记校样','Unmarked proof'):ct('当前成片','Current edit')):tr('原片')
 const compareName=source==='proof'?ct('对比校样','Compare proof'):ct('对比标记','Compare warnings')
 const target=proofing?{space:proof.space,intent:proof.intent,bpc:proof.bpc,dither:source==='clipping8'&&proof.model!=='CMYK'&&!!proof.dither,paper:source==='proof'&&!!proof.paper,format:'png'}:{}
 const picking=tool==='调色'&&proof.picking&&!compare
 const move=mode==='pan'||(tool!=='修形'&&tool!=='蒙版')
 const usePatch=reference?'{}':JSON.stringify({...patch,...(provisional?{points:provisional}:{})})
 // Quantized sizes avoid reallocating RT's preview for each pixel of a resize.
 const screen=Math.min(Math.max(w,h),Math.max(width,height)*window.devicePixelRatio)
 // Preserve sub-pixel lid and lip edits while scrubbing. Landmark fitting and
 // velocity grids are cached, so this does not trigger a full development.
 const liveEdge=patch.axes?clamp(Math.round(screen/128)*128,896,1152)
   :clamp(Math.round(screen/128)*64,384,zoom>1.2?768:doc.rtDraftEdge||576)
 const idleEdge=patch.axes?1280:clamp(Math.ceil(screen/128)*128,640,1280)
 const [refined,refine]=useState('')
 useEffect(()=>{
   if(!quick||!moving){refine('');return}
   const t=setTimeout(()=>refine(usePatch),220)
   return()=>clearTimeout(t)
 },[quick,moving,usePatch])
 const edge=quick?(!moving||refined===usePatch?idleEdge:liveEdge):usePatch==='{}'?1800:1152
 const query=JSON.stringify({source,canvas:quick?'srgb':canvas,paired,...target,edge,visual:doc.visual??doc.head,patch:JSON.parse(usePatch)})
 // Load the RAW before the first gesture. Never paint the warm-up frame.
 const wantsRT=doc.rtPreview&&(tool==='调色'||tool==='暗房'||tool==='智能面板')
 useEffect(()=>{
   if(!wantsRT||!area[0])return
   const timer=setTimeout(()=>api('develop/'+id+'/warm',{head:doc.head,edge:liveEdge}).catch(()=>{}),220)
   return()=>clearTimeout(timer)
 },[id,wantsRT,!!area[0]])
 const pos=(e:React.PointerEvent):XY=>{
   const r=el.current!.getBoundingClientRect()
   return [clamp((e.clientX-r.left-left)/scale,0,w-1),clamp((e.clientY-r.top-top)/scale,0,h-1)]
 }
 const fitAll=()=>{Z(1);B([0,0])}
 const setZoom=(n:number,x=0,y=0)=>{
    const next=clamp(n,1,Math.max(3,4/fit))
    Z(next);B(next===1?[0,0]:[(pan[0]-x)*next/zoom+x,(pan[1]-y)*next/zoom+y])
 }
 useLayoutEffect(()=>{
   // Keep the viewport and current zoom tile while settings cover the editor.
   const o=new ResizeObserver(([{contentRect:{width,height}}])=>{if(width&&height)A([width,height])})
   o.observe(el.current!)
   return()=>o.disconnect()
 },[])
 useEffect(()=>{
    if(!region)return
    const v=Math.max(fit,Math.min(3,area[0]/(1.35*region.w),area[1]/(1.35*region.h)))
    Z(v/fit);B([(w/2-region.x-region.w/2)*v,(h/2-region.y-region.h/2)*v])
 },[region])
 useEffect(()=>{if(buttons)setZoom(1/fit)},[buttons])
 useEffect(()=>{if(!focus)return;const t=pts[selected];if(t){
   const v=Math.max(fit,Math.min(3,Math.min(area[0],area[1])/(4.8*t.r)))
   Z(v/fit);B([(w/2-t.x)*v,(h/2-t.y)*v])}},[focus])
 // The staged processor is serial, but it can start the next frame while
 // the previous one goes through the local algorithm and display conversion.
 // Drop intermediate pointer events and reject late responses in both slots.
 const queue=useRef({latest:null as any,active:new Set<AbortController>(),context:'',issued:0,shown:0,closed:false})
 useEffect(()=>{
   const q=queue.current;q.closed=false
   return()=>{q.closed=true;q.latest=null;q.active.forEach(c=>c.abort());q.active.clear()}
 },[])
 useEffect(()=>{
   const q=queue.current
   // Keep proofs and 1:1 inspection on verified pixels.
   const wait=(pending||patch.develop&&!reference)&&!fastRT
   const context=JSON.stringify([doc.head,quick,source,paired,target,canvas])
   if(wait||q.context!==context){
     q.active.forEach(c=>c.abort());q.active.clear()
     q.context=context;q.latest=null
   }
   if(wait){P(false);return}
   q.latest={...JSON.parse(query),settings,draft:quick,head:doc.head,...(quick?{format:'rgba',moving}:{})}
   async function pump(){
     if(q.closed)return
     if(!q.latest){if(!q.active.size)P(false);return}
     if(q.active.size>=(q.latest.draft?2:1))return
     const {paired:pair,settings:rendered,...req}=q.latest;q.latest=null
     const ctl=new AbortController(),seq=++q.issued
     q.active.add(ctl);P(true)
     try{
       if(req.draft){
         const response=await request('view/'+id,req,ctl.signal)
         const [w,h]=(response.headers.get('X-Size')||'').split('x').map(Number)
         const rgba=await response.arrayBuffer()
         if(ctl.signal.aborted||seq<=q.shown)return
         if(response.headers.get('X-Render-Quality')!=='draft'||!w||!h||rgba.byteLength!==w*h*4)
           throw Error(ct('预览帧格式错误','Invalid preview frame'))
         const plane=raster.current
         if(!plane)return
         if(plane.width!==w||plane.height!==h){plane.width=w;plane.height=h}
         const ctx=plane.getContext('2d',{alpha:false})
         if(!ctx)throw Error(ct('预览画布不可用','Preview canvas is unavailable'))
         ctx.putImageData(new ImageData(new Uint8ClampedArray(rgba),w,h),0,0)
         q.shown=seq
         setShown(req.source==='current'?rendered:null);setHasRaster(true)
         if(performance.now()-lastHistogram.current>150)histogram(plane)
         return
       }
       const read=(body:any)=>api('view/'+id,body,true,ctl.signal)
       const [blob,reference]=await Promise.all([read(req),pair?read(unmarked(req)):null])
       if(!ctl.signal.aborted&&seq>q.shown){
         q.shown=seq
         U(URL.createObjectURL(blob))
         setShown(req.source==='current'?rendered:null)
         setClean(reference?URL.createObjectURL(reference):'')
       }
     }catch(e:any){
       if(!ctl.signal.aborted&&!q.latest&&seq===q.issued)report(e.message)
     }finally{
       q.active.delete(ctl)
       if(!ctl.signal.aborted)pump()
     }
   }
   if(scale>=.55&&!quick&&usePatch==='{}'&&area[0]){
     // Give a newly visible 1:1 tile first access to the operation worker.
     const later=setTimeout(pump,110)
     return()=>clearTimeout(later)
   }
   pump()
 },[query,fastRT,quick,pending,doc.head])
 useEffect(()=>{O('')},[canvas])
 useEffect(()=>{if(!compare||paired||orig)return
    let active=true
    api('view/'+id,{source:'original',edge:1800,canvas},true).then(blob=>{if(active)O(URL.createObjectURL(blob))}).catch(e=>report(e.message))
    return()=>{active=false}
 },[compare,paired,canvas,orig])
 useEffect(()=>()=>{if(clean)URL.revokeObjectURL(clean)},[clean])
 useEffect(()=>()=>{if(url)URL.revokeObjectURL(url)},[url])
 useEffect(()=>()=>{if(orig)URL.revokeObjectURL(orig)},[orig])
 useEffect(()=>()=>{if(tile){URL.revokeObjectURL(tile.url);if(tile.original)URL.revokeObjectURL(tile.original)}},[tile])
 useEffect(()=>{
    T(null)
    if(scale<.55||pending||usePatch!=='{}'||!area[0])return
    let active=true
    const ctl=new AbortController()
    const timer=setTimeout(async()=>{
      const x=clamp(Math.floor(-left/scale),0,w),y=clamp(Math.floor(-top/scale),0,h)
      const tw=Math.min(w-x,Math.ceil(area[0]/scale)+2),th=Math.min(h-y,Math.ceil(area[1]/scale)+2)
      if(tw<=0||th<=0)return
      const geometry={head:doc.head,rect:[x,y,tw,th],canvas,format:'png'}
      const req={...geometry,source,...target}
      const read=(body:any)=>api('view/'+id,body,true,ctl.signal)
      try{
        const [blob,original]=await Promise.all([read(req),compare?read(paired?unmarked(req):{...geometry,source:'original'}):null])
        if(active)T({url:URL.createObjectURL(blob),original:original&&URL.createObjectURL(original),x,y,tw,th})
      }catch(e:any){if(active)report(e.message)}
    },65)
    return()=>{active=false;ctl.abort();clearTimeout(timer)}
 },[query,area,scale,left,top,compare,pending])
 function histogram(picture:HTMLImageElement|HTMLCanvasElement){
   if(proofing)return
   lastHistogram.current=performance.now()
   const c=document.createElement('canvas');c.width=200;c.height=150;const ctx=c.getContext('2d')!
   ctx.drawImage(picture,0,0,200,150)
   const buf=ctx.getImageData(0,0,200,150).data,arr=Array(128).fill(0)
   for(let i=0;i<buf.length;i+=4) arr[Math.floor((buf[i]*.2126+buf[i+1]*.7152+buf[i+2]*.0722)/2)]++
   hist(arr)
 }
 function down(e:React.PointerEvent){
   if(!url)return
   const [x,y]=pos(e),r=el.current!.getBoundingClientRect()
   const rx=e.clientX-r.left-left,ry=e.clientY-r.top-top
   if(picking&&e.button===0){
     if(rx>=0&&ry>=0&&rx<width&&ry<height)onSample([Math.floor(x),Math.floor(y)])
     return
   }
   const base={a:e.clientX,b:e.clientY,pan}
   el.current!.setPointerCapture(e.pointerId)
   if(compare&&Math.abs(rx-splitX)<22){drag.current={type:'cut'};return}
   if(move||compare||e.button===1){drag.current={...base,type:'pan'};return}
   if(busy||rx<0||ry<0||rx>width||ry>height)return
   if(mode==='hq'||mode==='exclude'){setPrompts([...prompts,[x/w,y/h,mode==='hq'?1:0]]);return}
   if(mode==='warp'){
     let index=pts.findIndex(p=>Math.hypot(p.x+p.dx-x,p.y+p.dy-y)*scale<16)
     const next=[...pts]
     if(index<0){index=pts.length;next.push({name:'手动控制点',x,y,dx:0,dy:0,r:Math.min(w,h)*.09})}
     drag.current={...base,type:'warp',index,next};V(next);select(index);return
   }
   drag.current={...base,type:'paint',path:[[x,y]]};L([[x,y]])
 }
 function dragTo(e:React.PointerEvent){
   const d=drag.current;if(!d)return
   if(d.type==='pan'){B([clamp(d.pan[0]+e.clientX-d.a,-width*.49,width*.49),clamp(d.pan[1]+e.clientY-d.b,-height*.49,height*.49)]);return}
   const [x,y]=pos(e)
   if(d.type==='cut'){C(clamp(100*(x*scale-x0)/Math.max(1,x1-x0),1,99));return}
   if(d.type==='paint'){d.path.push([x,y]);L([...d.path]);return}
   const p=d.next[d.index]
   d.next[d.index]={...p,dx:clamp(x-p.x,-p.r,p.r),dy:clamp(y-p.y,-p.r,p.r)}
   V([...d.next])
 }
 function end(){
   const d=drag.current;drag.current=null;L([]);V(null)
   if(d?.type==='paint'){
      const stroke:Stroke={mode:mode==='add'?'add':'subtract',points:d.path,radius:size,kind:'brush'}
      act('stroke',mode==='add'?'画笔补选':'画笔擦除',{stroke})
   }
   if(d?.type==='warp')act('edit','移动控制点',{patch:{points:d.next}})
 }
 return <><div className="stage" ref={el} style={{cursor:!picking&&(move||compare)?'grab':'crosshair'}}
   onPointerDown={down} onPointerMove={dragTo} onPointerUp={end} onPointerCancel={()=>{drag.current=null;V(null);L([])}}
   onWheel={e=>{const r=el.current!.getBoundingClientRect();setZoom(zoom*Math.exp(-e.deltaY*.0015),e.clientX-r.left-area[0]/2,e.clientY-r.top-area[1]/2)}}
   onDoubleClick={()=>{if(move&&!picking)zoom===1?setZoom(1/fit):fitAll()}}>
   {url||quick||hasRaster?<div className="frame" style={{left,top,width,height}}>
     <img src={url||undefined} ref={img} style={{filter,visibility:hasRaster||!url?'hidden':'visible'}} draggable={false} alt={doc.meta.name}
       onLoad={e=>{if(!quick){setHasRaster(false);histogram(e.currentTarget)}}}/>
     <canvas className="rtRaster" ref={raster} aria-hidden="true" style={{filter,display:hasRaster?'block':'none'}}/>
     {tile&&<img src={tile.url} draggable={false} alt="" style={{left:tile.x*scale,top:tile.y*scale,width:tile.tw*scale,height:tile.th*scale}}/>}
     {frame&&<img key={frame.token} className="agentFrame" src={'/api/live/'+id+'/'+frame.token} alt="" draggable={false}
        onError={e=>{e.currentTarget.style.display='none'}}
        style={frame.rect?{left:frame.rect[0]*scale,top:frame.rect[1]*scale,width:frame.rect[2]*scale,height:frame.rect[3]*scale}:undefined}/>}
     {compare&&before&&<>
       <img src={before} draggable={false} alt={beforeName} style={{clipPath:'inset(0 '+(100-split)+'% 0 0)'}}/>
       {tile?.original&&<img src={tile.original} alt="" style={{left:tile.x*scale,top:tile.y*scale,width:tile.tw*scale,height:tile.th*scale,
         clipPath:'inset(0 '+clamp((tile.x+tile.tw-splitX/scale)/tile.tw*100,0,100)+'% 0 0)'}}/>}
       <div className="split" style={{left:split+'%'}} role="slider" tabIndex={0} aria-valuemin={1} aria-valuemax={99}
            aria-valuenow={Math.round(cut)} aria-label={ct('对比分界线','Comparison divider')}
            onKeyDown={e=>{
              const next:Record<string,number>={ArrowLeft:cut-2,ArrowRight:cut+2,Home:1,End:99}
              if(typeof next[e.key]==='number'){e.preventDefault();C(clamp(next[e.key],1,99))}
            }}>
         <Columns2 size={18} style={{top:splitY-16}}/>
       </div>
       {!paired&&<span className="beforeTag">{beforeName}</span>}
     </>}
     <svg width={width} height={height} viewBox={'0 0 '+w+' '+h}>
       {tool==='调色'&&proof.spot&&!compare&&<g transform={'translate('+(proof.spot[0]+.5)+' '+(proof.spot[1]+.5)+') scale('+1/scale+')'} fill="none" pointerEvents="none">
         <circle r="8" stroke="#090909" strokeWidth="4"/><circle r="8" stroke="#fff" strokeWidth="2"/>
         <path d="M-3 0h6 M0 -3v6" stroke="#000" strokeWidth="3"/><path d="M-3 0h6 M0 -3v6" stroke="white"/>
       </g>}
       {plan&&vectors&&!compare&&<Guides plan={plan} scale={scale}/>}
       {line.length>0&&<polyline points={[line[0],...line].map(p=>p.join(',')).join(' ')} stroke={mode==='add'?'#e52f59':'white'} strokeWidth={size*2} opacity={.64} fill="none" strokeLinecap="round" strokeLinejoin="round"/>}
       {tool==='修形'&&pts.map((p,i)=><g key={i}>
         {selected===i&&<circle cx={p.x+p.dx} cy={p.y+p.dy} r={p.r} fill="#ffffff16" stroke="white" strokeDasharray={6/scale} strokeWidth={1.2/scale}/>}
         <line x1={p.x} x2={p.x+p.dx} y1={p.y} y2={p.y+p.dy} stroke="white" strokeWidth={1/scale}/>
         <circle cx={p.x+p.dx} cy={p.y+p.dy} r={6/scale} stroke="#111" strokeWidth={2/scale} fill={selected===i?'#ff7045':'#fff'}/>
       </g>)}
       {tool==='蒙版'&&prompts.map(([x,y,l],i)=><circle key={i} cx={x*w} cy={y*h} r={6/scale} fill={l?'#ff7045':'#f04e64'} stroke="#111" strokeWidth={2/scale}/>)}
       {!busy&&!compare&&renderScenes(scale)}
     </svg>
   </div>:<span>{tr("正在读取照片…")}</span>}
   {paired&&before&&<span className="cmCanvasTag cmBefore">{beforeName}</span>}
   {reference&&<div className="cmCanvasTag">{reference==='standard'?ct('标准显影','Standard'):reference==='neutral'?ct('中性显影','Neutral'):'Unclipped'} · {ct('仅供对照','Reference only')}</div>}
   {proofing&&<div className={'cmCanvasTag'+(paired?' cmPaired':'')}>{source==='proof'?ct('软校样','Soft proof'):source==='gamut'?ct('色域警告','Gamut warning'):ct('裁切警告','Clipping')+(source==='clipping8'?' 8 bit':' 16 bit')} · {spaceNames[proof.space]||proof.profileName||'ICC'}{source==='proof'&&proof.paper?' · '+ct('纸白','Paper'):''}</div>}
   {(busy||pending||preview||patch.develop||tile||compare||showDiff||warpDiff)&&<div className="frameStatus">{patch.develop?
     (filter||patch.develop.temperature!==undefined||patch.develop.green!==undefined?ct('快速预览（近似）','Approximate preview'):fastRT?ct('RT 快速预览','RT preview'):ct('松开后显影','Release to render')):
     pending?(doc.rtError?ct('显影失败','Render failed'):ct('后台显影中','Rendering in background')):
     tr(busy?'正在处理':preview?'更新预览':compare?'拖动分界线':warpDiff?'方案差异 ×6':tile?'原尺寸采样':showDiff?'差异 ×4':'')}</div>}
 </div>
 <div className="zoomrow">
   <span className="dim">{w} × {h} px</span>
   <div className="zoomControls">
   <button title={tr("缩小")} onClick={()=>setZoom(zoom/1.3)}><Minus/></button>
   <button onClick={fitAll} title={tr("适应画布")}><Scan/>{Math.round(scale*100)}%</button>
   <button title={tr("放大")} onClick={()=>setZoom(zoom*1.3)}><Plus/></button>
   <button onClick={()=>setZoom(1/fit)} title={tr("原尺寸局部")}>1:1</button>
   </div>
   <button className={compare?'selected':''} aria-pressed={compare} onClick={()=>setCompare(!compare)} title={proofing?compareName:tr("对比原片")}><Columns2/>{proofing?compareName:tr("对比")}</button>
 </div></>
}
