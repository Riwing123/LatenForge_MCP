import {tr} from './i18n'
import {CanvasSpace,Proof,text as ct,spaceNames} from './ColorSpace'
import React,{useState,useEffect,useRef,useLayoutEffect} from 'react'
import {Guides,Region} from './Warp'
import {api,Doc,Point,Act,Tool,Stroke} from './api'
import type {Frame} from './Activity'
import {Minus,Plus,Scan,Columns2,Hand,MoveDiagonal,Eye,Undo2} from 'lucide-react'
type Mode='add'|'subtract'|'hq'|'exclude'|'pan'|'warp'
type XY=[number,number]
export type Prompts=[number,number,number][]
type Props={proof:Proof,onSample:(point:XY)=>void,canvas:CanvasSpace,renderScenes:(scale:number)=>React.ReactNode,vectors:boolean,warpDiff:boolean,region:Region|null,doc:Doc,act:Act,tool:Tool,mode:Mode,overlay:boolean,size:number,showDiff:boolean,selected:number,select:(i:number)=>void,prompts:Prompts,setPrompts:(p:Prompts)=>void,focus:number,compare:boolean,setCompare:(b:boolean)=>void,buttons:number,report:(e:string)=>void,hist:(a:number[])=>void,busy:boolean,patch:any}
const clamp=(n:number,l:number,h:number)=>Math.max(l,Math.min(h,n))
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
 const fastRT=doc.rtPreview&&canvas==='srgb'&&source==='current'
 const [clean,setClean]=useState('')
 const before=paired?clean:orig
 const beforeName=paired?(source.startsWith('clipping')?ct('无标记校样','Unmarked proof'):ct('当前成片','Current edit')):tr('原片')
 const compareName=source==='proof'?ct('对比校样','Compare proof'):ct('对比标记','Compare warnings')
 const target=proofing?{space:proof.space,intent:proof.intent,bpc:proof.bpc,dither:source==='clipping8'&&proof.model!=='CMYK'&&!!proof.dither,paper:source==='proof'&&!!proof.paper,format:'png'}:{}
 const picking=tool==='调色'&&proof.picking&&!compare
 const move=mode==='pan'||(tool!=='修形'&&tool!=='蒙版')
 const usePatch=reference?'{}':JSON.stringify({...patch,...(provisional?{points:provisional}:{})})
 const query=JSON.stringify({source,canvas,paired,...target,visual:doc.visual??doc.head,patch:JSON.parse(usePatch)})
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
 // Keep at most one request in flight and one trailing draft. A long drag must
 // show intermediate frames even when pointer events arrive every 16 ms.
 const queue=useRef<{latest:any,running:boolean,closed:boolean,ctl?:AbortController}>({latest:null,running:false,closed:false})
 useEffect(()=>{const q=queue.current;q.closed=false;return()=>{q.closed=true;q.latest=null;q.ctl?.abort()}},[])
 useEffect(()=>{
   const q=queue.current
   // A full-resolution CLI process is too costly for a pointer stream.
   // In proof/P3 or CLI-only mode, wait for the committed revision.
   if(patch.develop&&!fastRT&&!reference){q.latest=null;return}
   q.latest={...JSON.parse(query),draft:!!patch.develop&&fastRT,head:doc.head,edge:usePatch==='{}'?1800:1152}
   if(q.running)return
   async function pump(){
     q.running=true;P(true)
     while(q.latest&&!q.closed){
        const {paired:pair,...req}=q.latest;q.latest=null
        q.ctl=new AbortController()
        try{
          const read=(body:any)=>api('view/'+id,body,true,q.ctl!.signal)
          const [blob,reference]=await Promise.all([read(req),pair?read(unmarked(req)):null])
          const next=q.latest
          if(!q.closed&&(!next||(next.paired===pair&&['head','source','space','canvas','paper','intent','bpc','dither'].every(k=>next[k]===req[k])))){
            U(URL.createObjectURL(blob))
            setClean(reference?URL.createObjectURL(reference):'')
          }
        }catch(e:any){if(!q.closed&&!q.latest)report(e.message)}
     }
     q.running=false
     if(!q.closed)P(false)
   }
   pump()
 },[query,fastRT])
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
    if(scale<.55||usePatch!=='{}'||!area[0])return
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
    },200)
    return()=>{active=false;ctl.abort();clearTimeout(timer)}
 },[query,area,scale,left,top,compare])
 function histogram(){
   if(!img.current||proofing)return
   const c=document.createElement('canvas');c.width=200;c.height=150;const ctx=c.getContext('2d')!
   ctx.drawImage(img.current,0,0,200,150)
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
   {url?<div className="frame" style={{left,top,width,height}}>
     <img src={url} ref={img} draggable={false} alt={doc.meta.name} onLoad={histogram}/>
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
   {(busy||preview||patch.develop||tile||compare||showDiff||warpDiff)&&<div className="frameStatus">{patch.develop?(busy?ct('RT 正式显影中','RT rendering'):fastRT?ct('RT 快速预览 · 松开后精算','RT draft · release to render'):ct('松开后显影','Release to render')):tr(busy?'正在处理':preview?'更新预览':compare?'拖动分界线':warpDiff?'方案差异 ×6':tile?'原尺寸采样':showDiff?'差异 ×4':'')}</div>}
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
