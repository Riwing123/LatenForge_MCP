import React,{useState,useEffect,useRef,useCallback} from 'react'
import {createRoot} from 'react-dom/client'

import './studio.css'
import {InteractiveCanvas,Scene} from './InteractiveCanvas'
import {Bridge,readField,updateFields,scenesFor} from './Bridge'
import {PortraitPicker,PortraitControl} from './PortraitPicker'
import {PortraitStatus,usePortraitModel,useRecentPortrait,DraftOffer,AxisValue,AxisPreview} from './PortraitAxes'
import {axisChoice,Category,Choice,fields,pt} from './portrait'
import {LiveStatus,useActivity} from './Activity'
import {EditMark,EditStatus,useEditQueue} from './EditQueue'
import {lang,tr,setLanguage} from './i18n'
import {Aperture,SlidersHorizontal,Brush,ScanFace,Layers3,History,Camera,Undo2,Redo2,Download,ImagePlus,Pause,Play,ChevronLeft,ChevronRight,Sparkles,RefreshCcw,Lock,Unlock,Plus,Minus,Hand,X as XIcon,Eye,EyeOff,Trash2,Check,ChevronDown,ChevronUp,ArrowUp,ArrowDown,Sun,Focus,PenLine,Blend,RotateCcw,Clapperboard,Scan,MousePointer2,Image as Picture,SwitchCamera,Clock3,ArrowRight,Expand,Move,Settings2,Palette,Grid2X2,BrainCircuit} from 'lucide-react'
import {Act,api,Doc,Meta,Point,Tool,tools,toneLabels,hasMask,panelKey} from './api'
import {Library} from './Library'
import {LutLibrary} from './LutLibrary'
import {PanelCheck} from './PanelCheck'
import {PromptManager} from './PromptManager'
import {MessageSquareText} from 'lucide-react'
import {ExportDialog} from './ExportDialog'
import {ColorPanel,SensorHighlights} from './ColorPanel'
import {Professional,Recipes} from './Develop'
import {CanvasSpace,Proof,standard,text as ct} from './ColorSpace'
import {Canvas,Prompts} from './Canvas'
import {Sl} from './Slider'
import {WarpEditor,Compute,Region,Warp} from './Warp'
const icons={智能面板:Sparkles,调色:SlidersHorizontal,蒙版:Brush,修形:ScanFace,图层:Layers3,暗房:Aperture,历史:History,系统提示词:MessageSquareText}
// Keep saved looks renderable while the preset browser is disabled.
const enableLooks=false
const tabs=(['智能','专业','预设'] as const).filter(t=>enableLooks||t!=='预设')
function Histogram({values:v,meta}:{values:number[],meta:Meta}){
 const max=Math.max(...v,1)
 const info=meta.info
 const path=v.map((n,i)=>i*2+','+(61-59*Math.sqrt(n/max))).join(' ')
 return <div className="hist">
   <div className="histTitle"><span>{tr("明度分布")}</span><span>{info.camera||'RGB'} · sRGB</span></div>
   <svg viewBox="0 0 254 63" preserveAspectRatio="none" role="img" aria-label={tr("当前照片的明度分布")}>
   {[64,127,190].map(i=><path key={i} d={'M'+i+' 0v63'} stroke="#333" strokeDasharray="2 4"/>)}
   {v.length>0&&<><polygon points={'0,62 '+path+' 254,62'} fill="#ff7045" opacity=".18"/><polyline points={path} fill="none" stroke="#ff7045" strokeWidth="1.1"/></>}
   </svg>
   <div className="exif"><span>{info.iso?'ISO '+info.iso:'ISO —'}</span><span>{info.aperture?'ƒ/'+info.aperture:'ƒ/—'}</span>
    <span>{info.shutter?(info.shutter<1?'1/'+Math.round(1/info.shutter):info.shutter)+' s':'— s'}</span><span>{info.focal||'—'} mm</span></div></div>
}
function App(){
 const [,redraw]=useState(0)
 const [portrait,setPortrait]=useState<Choice[]>([])
 const viewer=useRef<HTMLElement>(null)
 const inspector=useRef<HTMLElement>(null)
 const [promptOpen,setPromptOpen]=useState(false)
 const promptButton=useRef<HTMLButtonElement>(null)
 const closePrompts=()=>{
   setPromptOpen(false)
   requestAnimationFrame(()=>promptButton.current?.focus({preventScroll:true}))
 }
 const [reference,setReference]=useState('')
 const [proof,setProof]=useState<Proof>(standard)
 const sampleId=useRef(0)
 const [canvas,canvasTo]=useState<CanvasSpace>(()=>localStorage.getItem('forge.canvas')==='display-p3'?'display-p3':'srgb')
 const setCanvas=(space:CanvasSpace)=>{localStorage.setItem('forge.canvas',space);canvasTo(space)}
 const draggingSlider=useRef<{input:Element,cancelled:boolean}|null>(null)
 const deferred=useRef<Doc|null>(null),[pins,togglePins]=useState(true)
 const [library,showLibrary]=useState(false)
 const [allDocs,setDocs]=useState<Meta[]>([]),[doc,D]=useState<Doc|null>(null),[err,E]=useState(''),[online,N]=useState(false)
 const docs=allDocs.filter(row=>!row.closed)
 const listVersion=useRef(0),[catalogVersion,catalogChanged]=useState(0)
 const [tool,Q]=useState<Tool>('智能面板'),[mode,M]=useState<any>('pan'),[size,F]=useState(75)
 const [colorTab,setColorTab]=useState<'专业'|'预设'>('专业')
 const tab=tool==='智能面板'?'智能':colorTab
 const [prompts,G]=useState<Prompts>([]),[overlay,O]=useState(false),[selected,I]=useState(0),[focus,J]=useState(0)
 const [vectors,showVectors]=useState(false),[warpDiff,showWarpDiff]=useState(false),[region,focusRegion]=useState<Region|null>(null)
 const [diff,Y]=useState(false),[compare,C]=useState(false),[zoom,B]=useState(0),[hist,H]=useState<number[]>([])
 const [history,L]=useState<any[]>([]),[exp,X]=useState(false),[job,W]=useState(''),[color,K]=useState('#d4e1eb')
 const [preview,V]=useState<any>({}),pr=useRef<any>({}),timer=useRef<any>(0),[note,T]=useState(''),[download,Z]=useState<any>(null)
 const [category,categoryTo]=useState<Category>('face')
 const [subject,setSubject]=useState({body:false,index:0})
 const [comparingAxes,compareAxes]=useState<AxisPreview>(null)
 const body=category==='body'
 const detection=usePortraitModel(doc,tool,body)
 const {recent:recentPortrait,dismiss:dismissDraft}=useRecentPortrait(doc)
 function resetPortrait(){
   setPortrait([]);categoryTo('face');setSubject({body:false,index:0})
 }
 useEffect(()=>{
   window.addEventListener('pc-panel',resetPortrait)
   return()=>window.removeEventListener('pc-panel',resetPortrait)
 },[])
 const active=useRef<Doc|null>(null),file=useRef<HTMLInputElement>(null),patch=useRef<HTMLInputElement>(null),writing=useRef(false)
 const blocked=!!(promptOpen||doc?.paused||job||library||exp||prompts.length||portrait.length||Object.keys(preview).length)
 const queue=useEditQueue()
 const live=useActivity(doc?.meta.id||'',blocked,queue.editing)
 const strip=useRef<HTMLDivElement>(null)
 useEffect(()=>{
   // Don't snap the strip back while browsing as another photo finishes.
   const host=strip.current,el=host?.querySelector<HTMLButtonElement>('.picked')
   if(host&&el&&(el.offsetLeft<host.scrollLeft||el.offsetLeft+el.offsetWidth>host.scrollLeft+host.offsetWidth))
     host.scrollLeft=el.offsetLeft-host.offsetWidth/2+el.offsetWidth/2
 },[doc?.meta.id,docs.length])
 const trial=!reference&&proof.source==='current'&&live.follow&&!blocked&&!compare&&!diff&&!warpDiff&&!overlay&&mode==='pan'?live.activity?.operation?.preview:undefined
 const frame=trial&&trial.head===doc?.head&&trial.rev===doc.rev?trial:undefined
 // Each release owns one history entry. Keep the next gesture responsive
 // until the server acknowledges its predecessor's compare-and-swap.
 type Batch={rev:number,items:{patch:any,title:string}[],done:Promise<void>}
 const batches=useRef(new Map<string,Batch>())
 function showPreview(){
  const pending=batches.current.get(active.current?.meta.id||'')
  if(!pending?.items.length){V(pr.current);return}
  const merged:any={}
  for(const p of [...pending.items.map(item=>item.patch),pr.current]){
   for(const [key,value] of Object.entries(p)){
    merged[key]=['develop','tone','params','mask'].includes(key)?{...merged[key],...value as object}:value
   }
  }
  V(merged)
 }
 const clear=()=>{pr.current={};showPreview();clearTimeout(timer.current)}
 const setDoc=(d:Doc,ack=false)=>{
  const old=active.current
  if(old?.meta.id===d.meta.id&&(old.rev>d.rev||(old.rev===d.rev&&old.panelRev>d.panelRev)))return
  const sameHead=old?.meta.id===d.meta.id&&old.head===d.head
  if(sameHead&&!old.state.rt.pending&&d.state.rt.pending&&d.rev===old.rev)return
  if(old?.meta.id===d.meta.id&&old.visual===d.visual&&old.panelRev<d.panelRev&&Object.keys(pr.current).length){
    deferred.current=d;return
  }
  if(old?.meta.id!==d.meta.id){
   deferred.current=null;setReference('');setProof(standard);resetPortrait();togglePins(true);showVectors(false);showWarpDiff(false);focusRegion(null);C(false);Y(false);G([]);I(0);O(false);J(0);B(0);H([]);Z(null);T('')
   localStorage.setItem('photocore.doc',d.meta.id)
   const url=new URL(location.href)
   if(url.searchParams.get('doc')!==d.meta.id){
    url.searchParams.set('doc',d.meta.id)
    window.history.replaceState(null,'',url)
   }
  }
  const editing=Object.keys(pr.current).length>0&&old?.meta.id===d.meta.id
  if(editing&&!ack&&!sameHead&&old?.visual!==d.visual)E('照片已在另一端更新，未提交的预览已取消')
  if(!editing)deferred.current=null
  active.current=d;D(d)
  if(ack||sameHead&&editing)showPreview()
  else if(!editing||old?.visual!==d.visual)clear()
 }
 const refreshQuality=async(id:string,head:number,retry=false)=>{
   try{
    const next:Doc=await (retry?api('develop/'+id+'/retry',{head}):api('doc/'+id))
    if(active.current?.meta.id===id&&active.current.head===head&&next.head===head)setDoc(next)
   }catch(e:any){if(active.current?.meta.id===id)E(e.message)}
 }
 useEffect(()=>{
   if(!doc?.state.rt.pending||doc.rtError)return
   // Also covers a lost completion event or a server restart.
   const id=setInterval(()=>refreshQuality(doc.meta.id,doc.head),2000)
   return()=>clearInterval(id)
 },[doc?.meta.id,doc?.head,doc?.state.rt.pending,doc?.rtError])
 function receiveReview(id:string,visual:string,schema:string,review:Doc['panelReview']){
   const current=active.current
   if(!current||current.meta.id!==id||current.visual!==visual||current.schema!==schema)return
   active.current={...current,panelReview:review}
   D(active.current)
 }
 async function list(){
  const version=++listVersion.current
  const all:Meta[]=await api('docs')
  if(version!==listVersion.current)return
  setDocs(all)
  const rows=all.filter(row=>!row.closed)
  const closed=(id?:string)=>!!id&&all.some(row=>row.id===id&&row.closed)
  if(closed(requested.current)){
    sequence.current++;requested.current='';guard.current=undefined
  }
  if(closed(active.current?.meta.id)){
    active.current=null;deferred.current=null;clear();D(null);resetPortrait();G([]);X(false);Z(null);T('')
    localStorage.removeItem('photocore.doc')
    const url=new URL(location.href)
    url.searchParams.delete('doc')
    window.history.replaceState(null,'',url)
  }
  if(!requested.current&&!active.current&&rows.length){
    const target=new URLSearchParams(location.search).get('doc')
    const last=localStorage.getItem('photocore.doc')
    await open(rows.find((r:Meta)=>r.id===target)?.id||rows.find((r:Meta)=>r.id===last)?.id||rows[0].id)
  }
 }
 const requested=useRef(''),sequence=useRef(0),guard=useRef<(()=>boolean)|undefined>(undefined)
 async function open(id:string,canSwitch?:()=>boolean){
  const n=++sequence.current
  requested.current=id;guard.current=canSwitch
  try{
   const d=await api('doc/'+id)
   if(n===sequence.current&&(!canSwitch||canSwitch())){setDoc(d);return d as Doc}
  }catch(e:any){if(n===sequence.current)E(e.message)}
  finally{if(n===sequence.current){requested.current='';guard.current=undefined}}
 }
 async function choosePhoto(id:string){
   const unread=queue.items.get(id)?.unread
   if(allDocs.some(row=>row.id===id&&row.closed)){
     try{await api('filmstrip',{ids:[id],visible:true})}catch(e:any){E(e.message);return}
   }
   const d=await open(id)
   if(!d)return
   if(unread&&(d.state.warp||d.state.custom||d.scenes.length||d.ui.some(b=>b.type==='Portrait'&&b.bind))){
     go('智能面板')
   }
   queue.seen(id,d.rev).catch(e=>E(e.message))
 }
 useEffect(()=>{
   list().catch(e=>E(e.message))
   let alive=true,retry:any,ws:WebSocket
   function connect(){
    ws=new WebSocket('ws://'+location.host+'/events')
    ws.onopen=()=>{N(true);live.connect(ws);queue.refresh();const d=active.current;if(d)open(d.meta.id);window.dispatchEvent(new Event("pc-inbox"));window.dispatchEvent(new Event('pc-prompts'))}
    ws.onclose=()=>{N(false);live.connect(null);if(alive)retry=setTimeout(async()=>{
      try{await fetch('/',{cache:'no-store'})}catch{}
      if(alive){connect();list().catch(()=>{})}
    },1600)}
    ws.onmessage=e=>{
      const m=JSON.parse(e.data)
      if(m.event==='prompts'){window.dispatchEvent(new Event('pc-prompts'));return}
      if(m.event==='activity'){live.receive(m,open);return}
      if(m.event==='library')list().catch(e=>E(e.message))
      if(m.event==='catalog')catalogChanged(v=>v+1)
      if(m.event==='inbox'||m.event==='doc')queue.refresh()
      if((requested.current||active.current?.meta.id)!==m.doc)return
      if(requested.current&&active.current?.meta.id!==m.doc){
        if(m.event==='doc'||m.event==='panel')open(m.doc,guard.current)
        return
      }
      if(m.event==='inbox')window.dispatchEvent(new Event('pc-inbox'))
      if(m.event==='developed'&&m.head===active.current?.head)refreshQuality(m.doc,m.head)
      if(m.event==='panelReview')receiveReview(m.doc,m.visual,m.schema,m.review)
      if(m.event==='panel')open(m.doc)
      if(m.event==='doc'&&m.rev>active.current!.rev&&(m.actor==='agent'||(!writing.current&&!batches.current.has(m.doc)))){
        open(m.doc)
        if(m.actor==='agent'&&(m.op==='ui'||m.op==='custom'||m.op==='design'))T('智能面板已更新')
      }
    }
   }
   connect();return()=>{alive=false;clearTimeout(retry);ws.close()}
 },[])
 useEffect(()=>{if(tool==='历史'&&doc)api('history/'+doc.meta.id).then(L).catch(e=>E(e.message))},[tool,doc?.rev,doc?.meta.id])
 useEffect(()=>{if(note){const t=setTimeout(()=>T(''),3500);return()=>clearTimeout(t)}},[note])
 const act:Act=async(op,title,extra={})=>{
   const id=active.current?.meta.id
   const batch=id&&batches.current.get(id)
   if(batch){
     await batch.done
     if(active.current?.meta.id!==id||active.current.rev!==batch.rev||batch.items.length)return
   }
   const d=active.current;if(!d||writing.current)return
   writing.current=true;W(title);E('')
   try{
    const out=await api('change/'+d.meta.id,{op,title,base:d.rev,request:crypto.randomUUID(),background:true,...extra})
    if(active.current?.meta.id===d.meta.id){
      setDoc(out)
      if(op==='segment'||op==='stroke'||op==='refine'||op==='matte')O(true)
      if(op==='clear_mask'){G([]);O(false)}
    }
   }catch(e:any){E(e.message);clear();if(active.current?.meta.id===d.meta.id)await open(d.meta.id)}
   finally{writing.current=false;W('')}
 }
 function go(tool:Tool){
   sampleId.current++
   if(tool==='系统提示词'){setPromptOpen(true);return}
   setReference('');flush();showVectors(false);showWarpDiff(false);Q(tool)
   if(tool!=='调色')setProof(q=>q.source==='current'&&!q.spot&&!q.picking?q:{...q,source:'current',picking:false,pickFor:undefined,band:undefined,spot:undefined})
   M(tool==='蒙版'?'hq':tool==='修形'?'warp':'pan');O(tool==='蒙版');C(false);Y(false)
   if(tool==='智能面板'||tool==='调色'||tool==='暗房')inspector.current?.scrollTo(0,0)
 }
 function selectTab(next:typeof tabs[number]){
   if(next===tab)return
   if(next!=='智能')setColorTab(next)
   go(next==='智能'?'智能面板':'调色')
 }
 async function submit(id:string,batch:Batch){
   try{
    while(batch.items.length){
     const item=batch.items[0]
     const out:Doc=await api('change/'+id,{op:'edit',base:batch.rev,request:crypto.randomUUID(),background:true,...item})
     if(out.rev!==batch.rev+1)throw Error(tr('版本已更新，请重新观察'))
     batch.rev=out.rev
     batch.items.shift()
     if(active.current?.meta.id===id)setDoc(out,true)
    }
   }catch(e:any){
    if(active.current?.meta.id===id){
     batches.current.delete(id)
     E(e.message);clear();await open(id)
    }
   }finally{
    if(batches.current.get(id)===batch)batches.current.delete(id)
   }
 }
 function edit(patch:any,title:string,gesture=false){
   const d=active.current
   if(!d||writing.current)return Promise.resolve()
   const id=d.meta.id
   const batch=batches.current.get(id)
   const immediate=gesture||patch.develop||patch.tone||patch.params||d.state.rt.pending
   if(!batch&&(!immediate||patch.develop?.pp3||patch.develop?.profile))return act('edit',title,{patch})
   if(batch){
     batch.items.push({patch,title});showPreview()
     return batch.done
   }
   const created:Batch={rev:d.rev,items:[{patch,title}],done:Promise.resolve()}
   batches.current.set(id,created)
   E('');showPreview()
   created.done=submit(id,created)
   return created.done
 }
 function draft(key:string,item:any,label:string){
    if(writing.current||draggingSlider.current?.cancelled)return
    pr.current={...pr.current,[key]:item};showPreview();clearTimeout(timer.current)
    // Pointer drags end on release, even if the user pauses to inspect a frame.
    if(!draggingSlider.current)timer.current=setTimeout(()=>flush(label),600)
 }
 function cancelScene(){clear();if(deferred.current)setDoc(deferred.current)}
 function flush(title='调整参数'){
   if(!Object.keys(pr.current).length||writing.current)return
   const v=pr.current;pr.current={};clearTimeout(timer.current);edit(v,title,true)
 }
 async function upload(files:FileList|null,asPatch=false){
   if(!files?.length)return
   const current=active.current
   try{
    for(const f of Array.from(files)){
     W('导入 '+f.name);const body=new FormData();body.append('file',f)
     const r=await api('upload?patch='+asPatch,body)
     if(asPatch&&current&&current===active.current){
       const {w,h}=current.meta
       await act('patch','局部素材 · '+f.name,{asset:r.asset,rect:[0,0,w,h]})
     }else if(!asPatch){setDoc(r);await list()}
    }
   }catch(e:any){E(e.message)}finally{W('');if(file.current)file.current.value='';if(patch.current)patch.current.value=''}
 }
 async function output(format:string){
   if(!doc)return
   X(false);W('正在导出');Z(null)
   try{const result=await api('export/'+doc.meta.id,{format,head:doc.head});if(active.current?.meta.id===doc.meta.id)Z(result)}catch(e:any){E(e.message)}finally{W('')}
 }
 const index=docs.findIndex(i=>i.id===doc?.meta.id)
 function cycle(dir:number){if(!job&&docs.length)choosePhoto(docs[(index+dir+docs.length)%docs.length].id)}
 useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(library||exp||promptOpen)return
      if(e.key==='Escape'){
        sampleId.current++
        setReference('');X(false);E('');Z(null);C(false)
        if(proof.source!=='current'||proof.picking||proof.spot)setProof({...proof,source:'current',spot:undefined,picking:false,pickFor:undefined})
        if(draggingSlider.current)draggingSlider.current.cancelled=true
        if(draggingSlider.current||(e.target instanceof HTMLInputElement&&e.target.type==='range'))cancelScene()
      }
      if(e.defaultPrevented||(e.target as Element)?.closest('.pc-scene'))return
      if(['INPUT','TEXTAREA','SELECT'].includes((e.target as HTMLElement)?.tagName))return
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();if(!job)act(e.shiftKey?'redo':'undo','切换版本')}
      if(e.key==='ArrowRight')cycle(1)
      if(e.key==='ArrowLeft')cycle(-1)
      if(e.key==='\\')C(!compare)
    }
    window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)
 })
 const language=<button className="language" title={tr(lang==='zh'?'English':'简体中文')} onClick={()=>{setLanguage(lang==='zh'?'en':'zh');redraw(x=>x+1)}}>{tr(lang==='zh'?'EN':'中')}</button>
 const head=<header><div className="logo"><img src="/assets/aperture.svg" alt=""/><h1>Latent Forge</h1></div>
  <div className="source"><span>{tr(doc?.meta.name||'工作室')}</span><span>{doc?.meta.raw?'RAW':doc?.meta.name.split('.').pop()?.toUpperCase()}</span></div>
  <div className="stamp"><i className={online?'online':''}/>{tr(!online?'离线':job||(doc?.paused?'已接管':doc?tr('已保存 · V')+doc.rev:'已连接'))}</div>
  <div className="headBtns">
   {language}
   <Compute/>
   <button disabled={!doc?.undo||!!job} onClick={()=>act('undo','撤销')} title={tr("撤销 (Ctrl Z)")}><Undo2/></button>
   <button disabled={!doc?.redo||!!job} onClick={()=>act('redo','重做')} title={tr("重做 (Ctrl Shift Z)")}><Redo2/></button>
   <button title={tr(doc?.paused?'恢复 Agent 写入':'暂停 Agent 写入并接管')} className="take" disabled={!doc||!!job} onClick={()=>act('pause','接管')} >{doc?.paused?<Play/>:<Pause/>}<span>{tr(doc?.paused?'恢复':'接管')}</span></button>
   <button title={tr("导入照片")} disabled={!!job} onClick={()=>file.current?.click()}><ImagePlus/><span>{tr("导入")}</span></button>
   <button className="primary" disabled={!doc||!!job||!!Object.keys(preview).length}
     onClick={()=>{E('');T('');Z(null);X(true)}}><Download/>{tr("导出")}</button>
  </div>
  <input ref={file} type="file" multiple hidden accept=".arw,.cr2,.dng,.cr3,.nef,.jpg,.jpeg,.tiff,.tif,.webp,.png,.raf,.orf" onChange={e=>upload(e.target.files)}/>
  <input ref={patch} hidden type="file" accept="image/jpeg,image/png,image/tiff" onChange={e=>upload(e.target.files,true)}/>
 </header>
 const notices=<><PromptManager visible={promptOpen} close={closePrompts} photo={doc?.meta.name} language={language}/>
  {library&&<Library docs={allDocs} catalogVersion={catalogVersion} refresh={list}
   choose={d=>{showLibrary(false);setDoc(d);queue.seen(d.meta.id,d.rev).catch(e=>E(e.message));list().catch(e=>E(e.message))}}
   close={()=>showLibrary(false)} upload={()=>file.current?.click()}/>}
  {exp&&doc&&<ExportDialog key={doc.meta.id} doc={doc} proofTarget={proof} setJob={W} close={()=>X(false)}
    done={result=>{X(false);Z(result)}}/>}
  {(err||note||download)&&<div className="toast" role="status">{tr(err||note)||(download&&<a href={'/api/files/'+encodeURIComponent(download.name)} download title={download.path}>{tr("已保存 ")}{download.name}{tr(" · 下载副本")}</a>)}<button title={tr("关闭提示")} onClick={()=>{E('');T('');Z(null)}}><XIcon/></button></div>}</>
 if(!doc)return <>{notices}{!promptOpen&&<>{head}<EditStatus docs={allDocs} items={queue.items} current="" choose={choosePhoto} disabled={!!job}/>
   <div className="empty"><img width="52" src="/assets/aperture.svg" alt="Latent Forge"/><h2>{tr("打开照片开始编辑")}</h2><p>{tr("支持 JPEG、TIFF、PNG 与相机 RAW")}</p><button className="primary" disabled={!!job} onClick={()=>file.current?.click()}>{tr(job||'从本机导入')}</button><button onClick={()=>showLibrary(true)}>{tr("本地图库")}</button>
    <button ref={promptButton} onClick={()=>go('系统提示词')}><MessageSquareText/>{tr('系统提示词')}</button>
   </div><LiveStatus activity={live.activity}/></>}</>
 const {meta,state:s}=doc,tone={...s.tone,...preview.tone},mask={...s.mask,...preview.mask},pts:Point[]=preview.points||s.points,point=pts[selected],layers=preview.layers||s.layers
 const develop={...s.develop,...preview.develop}
 const saveRT=(v:Record<string,any>,label:string)=>edit({develop:v},label)
 const draftRT=(v:Record<string,any>,label:string)=>draft('develop',{...pr.current.develop,...v},label)
 const resetRT=()=>saveRT({profile:meta.raw?'standard':'neutral'},ct('重置显影','Reset processing'))
 function samplePhoto(spot:[number,number]){
   setProof(q=>({...q,spot,picking:false,pickFor:undefined}))
 }
 const plan:Warp|undefined=preview.warp||s.warp
 const countPins=s.points.length+(plan?.controls.reduce((count,c)=>count+c.pulls.length,0)||0)
 const countLayers=s.layers.length+1
 const warpDifference=()=>{showWarpDiff(!warpDiff);C(false);Y(false)}
 const editor=plan?<WarpEditor plan={plan} save={(p,label)=>edit({warp:p},label)} change={(p,label)=>draft('warp',p,label)}
   finish={flush} vectors={vectors} show={showVectors} difference={warpDiff} compare={warpDifference} focus={r=>{focusRegion(r);C(false)}}/>:null
 function param(k:string,label?:string,min=-100,max=100,step=1,unit=''){
   const [which,prop,axis]=k.split('.')
   if(which==='warp'&&plan){
     const control=plan.controls.find(c=>c.id===prop)
     if(!control)return null
     return <Sl label={label||control.label} value={control.value} {...{min,max,step,unit}}
       change={value=>draft('warp',{...plan,enabled:true,controls:plan.controls.map(c=>c===control?{...c,value}:c)},control.label)} finish={()=>flush(control.label)}/>
   }
   if(which==='points'){
     const index=Number(prop),p=pts[index],a=axis as 'dx'|'dy'|'r'
     if(!p)return <button className="block" onClick={()=>go('修形')}><Move/>{tr("添加控制点 ")}{index+1}</button>
     const lo=a==='r'?Math.max(1,Math.ceil(Math.max(Math.abs(p.dx),Math.abs(p.dy)))):-Math.floor(p.r)
     const hi=a==='r'?Math.max(1600,p.r):Math.floor(p.r)
     const title=label||p.name
     return <Sl label={title} value={p[a]} min={Math.min(p[a],Math.max(lo,min))} max={Math.max(p[a]+.01,Math.min(hi,max))} unit={unit||'px'} step={step} change={v=>draft('points',pts.map((q,i)=>i===index?{...q,[a]:v}:q),title)} finish={()=>flush(title)}/>
   }
   const src=which==='tone'?tone:which==='mask'?mask:which==='develop'?develop:{...s.custom?.params,...preview.params}
   const l=label||toneLabels[prop]||(k==='mask.feather'?'羽化':prop)
   return <Sl label={l} value={src[prop]} {...{min,max,step,unit}} change={v=>which==='develop'?draftRT({[prop]:v},l):draft(which==='custom'?'params':which,{...src,[prop]:v},l)} finish={()=>flush(l)}/>
 }
 const look=preview.look??s.look
 const filmPanel=enableLooks&&<><h3>{tr("胶片模拟")}</h3>
   <div className="options grid2">{[['negative','暖调负片'],['chrome','冷调反转'],['silver','黑白银盐'],['','移除 LUT']].map(([kind,name])=><button key={kind} className={look?.name===name?'selected':''} onClick={()=>act('film',name,{kind})}>{tr(name)}</button>)}</div>
 </>
 const lutPanel=<div className="lutControls">
   <LutLibrary key={meta.id} current={look} report={E} notify={T} busy={W} apply={(next,title)=>{
     if(active.current?.meta.id!==meta.id)return
     if(active.current.rev!==doc.rev||writing.current){E('照片已更新，请从 LUT 库重新选择');return}
     return edit({look:next},title)
   }}/>
   {look&&<>
     <div className="line">
       <span title={look.name}>{look.name}</span>
       <button type="button" title={tr("移除 LUT")} aria-label={tr("移除 LUT")} onClick={()=>edit({look:null},'移除 LUT')}><XIcon/></button>
     </div>
     <Sl label="LUT 强度" value={Math.round(look.strength*100)} min={0} max={100} unit="%" change={v=>draft('look',{...look,strength:v/100},'LUT 强度')} finish={()=>flush('LUT 强度')}/>
   </>}
 </div>
 const scenes=scenesFor(doc)
 const interactive=(scene:Scene,scale=1)=><InteractiveCanvas scene={scene} key={meta.id+':'+scene.id}
   width={meta.w} height={meta.h} scale={scale} overlay={!!scene.overlay} lang={lang} controlLabels={doc.controlLabels}
   read={key=>readField(doc,preview,key)} change={patch=>{
     if(writing.current||active.current?.visual!==doc.visual)return
     clearTimeout(timer.current);pr.current=updateFields(doc,pr.current,patch);showPreview()
   }} finish={()=>flush(scene.label[lang])} cancel={cancelScene}/>
 const person=subject.body===body&&(!detection.model||subject.index<detection.model.people.length)?subject.index:0
 const axisPatch=(values:AxisValue[])=>({master:s.master,values})
 const axisValues:AxisValue[]=preview.axes?.values??(s.axes??[]).map(({id,side,value,person})=>({id,side,value,person}))
 // Hold-to-compare is a display-only patch. Keep the saved history, the
 // pending slider draft, other subjects and the agent's warp unchanged.
 const available=detection.model?.people[person]??{}
 const inScope=(v:AxisValue)=>v.person===person&&fields[v.id]?.body===body
 const scoped=axisValues.filter(inScope)
 const localChoices=scoped.map(axisChoice)
 const withoutSubject=axisValues.filter(v=>!inScope(v))
 const legacyAxes=(s.axes??[]).filter(v=>inScope(v)&&(v.version??1)<4&&available[v.id]?.includes(v.side)).length
 const refitPatch={...axisPatch(axisValues),refit:person,refitModel:body?'pose':'face'}
 const canvasPatch=tool==='修形'&&comparingAxes
  ?{...preview,axes:comparingAxes==='refit'?refitPatch:axisPatch(withoutSubject)}:preview
 // Saved layouts from the old picker have no bindings. Show the existing
 // editor once if the layout doesn't already expose the plan.
 const legacyPortrait=doc.ui.some(b=>b.type==='WarpEditor'||b.bind?.startsWith('warp.')||(b.type==='Portrait'&&b.bind))
   ?-1:doc.ui.findIndex(b=>b.type==='Portrait')
 const controls=doc.ui.map((b,i)=>{
   let node
   switch(b.type){
    case 'Portrait':{
      if(!b.bind){
        if(i===legacyPortrait)node=editor||<p className="help">{lang==='zh'?'当前方案没有可微调的人像参数。':'No adjustable portrait parameters in this plan.'}</p>
        break
      }
      node=<PortraitControl field={b}>{param(b.bind,b.label&&pt(b.label),b.min,b.max,b.step,b.unit)}</PortraitControl>
      break
    }
    case 'WarpEditor':node=editor;break
    case 'WarpDifference':node=plan?<button className="block" onClick={warpDifference}><Blend/>{tr(warpDiff?'关闭差异':b.label||'方案差异')}</button>:null;break
    case 'heading':node=<h3>{tr(b.label)}</h3>;break
    case 'note':node=<details className="hint"><summary>{tr('说明')}</summary>{tr(b.label)}</details>;break
    case 'Slider':node=param(b.bind,b.label,b.min,b.max,b.step,b.unit);break
    case 'CompareView':node=<button className="block" onClick={()=>C(!compare)}><Blend/>{tr(b.label||'对比原片')}</button>;break
    case 'CropView':node=<button className="block" onClick={()=>B(zoom+1)}><Scan/>{tr(b.label||'原尺寸观察')}</button>;break
    case 'MaskEditor':node=<button className="block" onClick={()=>go('蒙版')}><Brush/>{tr(b.label||'编辑蒙版')}</button>;break
    case 'PointEditor':node=<button className="block" onClick={()=>{go('修形');J(focus+1)}}><Move/>{tr(b.label||'编辑控制点')}</button>;break
    case 'Reset':node=<button className="block" onClick={resetRT}>{tr("还原影调")}</button>;break
    case 'Histogram':node=<Histogram meta={meta} values={hist}/>;break
   }
   return <React.Fragment key={b.type+'-'+(b.bind||b.label||'')+'-'+i}>{node}</React.Fragment>
 })
 const panel=<>
 {(tool==='智能面板'||tool==='调色')&&<>
   <div className="tabs">{tabs.map(t=><button className={tab===t?'selected':''} key={t} onClick={()=>selectTab(t)}>{tr(t)}</button>)}</div>
   {enableLooks&&tab==='预设'?<>{filmPanel}</>:<>
    {s.custom&&<PanelCheck key={meta.id+doc.visual} doc={doc} report={E}
      receive={r=>receiveReview(meta.id,doc.visual,doc.schema,r)}
      change={toneStage=>edit({toneStage},'局部调色顺序')}/>}
    {tab==='专业'&&<>
     <ColorPanel key={meta.id} {...{doc,act,proof,canvas,setCanvas}} setProof={q=>{
       if(q.picking||((q.source==='current')!==(proof.source==='current')))C(false)
       setProof(q)
     }} save={edit} drafting={!!s.rt.pending||Object.keys(preview).length>0} openRaw={()=>go('暗房')}/>
     {proof.source==='current'&&<Histogram values={hist} meta={meta}/>}
     {lutPanel}
    </>}
    <div className="sectionTitle"><strong>{tab==='智能'?<><Sparkles/>{tr("智能面板")}</>:<><Settings2/>{ct('专业调色','Professional')}</>}</strong>
    <button title={tr("重置影调")} onClick={resetRT}><RotateCcw/></button></div>
    {tab==='智能'?<>
     {scenes.filter(v=>!v.overlay).map(v=>interactive(v))}
     {scenes.some(v=>v.overlay)&&<button className="block" onClick={()=>togglePins(!pins)}>{pins?<Eye/>:<EyeOff/>}{tr('画布锚点')}</button>}
     {controls}</>:<Professional key={meta.id} doc={doc} values={develop} save={saveRT} draft={draftRT} flush={flush} cancel={cancelScene}/>}
    </>}
 </>}
 {tool==='蒙版'&&<>
   <h2>{tr("选区与蒙版")}</h2>
   <div className="line"><span>{tr(mask.label)} · {mask.strokes.length}{tr(" 笔")}</span><button onClick={()=>O(!overlay)} title={tr("显示选区")}>{overlay?<Eye/>:<EyeOff/>}{tr("叠加")}</button></div>
   <h3>{tr("HQ-SAM 点选")}</h3>
   <div className="options">{[['hq','加入点'],['exclude','排除点'],['pan','平移']].map(([k,n])=><button className={mode===k?'selected':''} key={k} onClick={()=>M(k)}>{tr(n)}</button>)}</div>
   <div className="line"><button disabled={!prompts.length} onClick={()=>G(prompts.slice(0,-1))}><Undo2/>{tr("撤点")}</button><button className="soft" disabled={!prompts.length} onClick={()=>act('segment','HQ-SAM',{kind:'hq',points:prompts})}>{tr("生成选区 · ")}{prompts.length}</button></div>
   <h3>{tr("人像分区")}</h3>
   <div className="options grid3">{[['person','人物'],['hair','头发'],['face','脸部'],['clothes','服饰'],['body','皮肤'],['accessories','配饰']].map(([k,n])=><button key={k} onClick={()=>act('segment',n,{kind:k})}>{tr(n)}</button>)}</div>
   <h3>{tr("手工修正")}</h3>
   <div className="options"><button className={mode==='add'?'selected':''} onClick={()=>M('add')}><Plus/>{tr("补选")}</button><button className={mode==='subtract'?'selected':''} onClick={()=>M('subtract')}><Minus/>{tr("擦除")}</button></div>
   <Sl label={tr("画笔半径")} value={size} min={2} max={400} unit="px" change={F}/>
   {param('mask.feather','羽化',0,100,1,'px')}
   <div className="options"><button className={mask.invert?'selected':''} onClick={()=>edit({mask:{invert:!mask.invert}},'反选')}>{tr("反选")}</button><button disabled={!hasMask(mask)} onClick={()=>act('refine','导向滤波')}>{tr("优化边缘")}</button><button onClick={()=>act('clear_mask','清空选区')}>{tr("清空")}</button></div>
   <button className="block" disabled={!hasMask(mask)} onClick={()=>act('matte','ViTMatte 边缘细化')}><Sparkles/>{tr("ViTMatte 精细抠图")}</button>
   <h3>{tr("局部调色")}</h3>{param('tone.localEV','曝光',-3,3,.05,'EV')}{param('tone.localSat','饱和度')}
   <button className="block" disabled={!hasMask(mask)&&!s.protection} onClick={()=>act(s.protection?'unlock':'protect','保护区域')}>{s.protection?<Unlock/>:<Lock/>}{tr(s.protection?'解除保护':'锁定选区内的像素')}</button>
 </>}
 {tool==='修形'&&<>
  <PortraitStatus {...detection} body={body} person={person} changed={scoped.length}
    choose={index=>{setSubject({body,index});setPortrait([])}}
    legacy={legacyAxes} refit={()=>edit({axes:refitPatch},ct('更新此人直调算法','Update direct edits'),true)}
    comparing={comparingAxes} compare={compareAxes}
    reset={()=>{setPortrait([]);edit({axes:axisPatch(withoutSubject)},ct('重置此人调整','Reset subject'),true)}}/>
  {recentPortrait&&!portrait.length&&(detection.model||detection.error)&&
   <DraftOffer draft={recentPortrait} person={person} body={body} available={available} values={axisValues}
     apply={v=>edit({axes:axisPatch(v)},ct('应用人像草稿','Apply portrait draft'),true)}
     restore={setPortrait} dismiss={dismissDraft}/>}
  <PortraitPicker current={category} choices={portrait} person={person} values={axisValues}
    available={available} loading={!detection.model&&!detection.error}
    edit={(v,title,commit)=>commit?edit({axes:axisPatch(v)},title,true):draft('axes',axisPatch(v),title)}
    finish={flush} update={(c,next)=>{categoryTo(c);setPortrait(next)}}/>
  <h2>{tr("局部修形")}</h2>
  {editor}
  <div className="options"><button className={mode==='warp'?'selected':''} onClick={()=>M('warp')}><Move/>{tr("拖动形变")}</button><button className={mode==='pan'?'selected':''} onClick={()=>M('pan')}><Hand/>{tr("平移")}</button></div>
  <h3>{tr("控制点 · ")}{pts.length}</h3>
  {pts.map((p,i)=><button className={'block '+(selected===i?'selected':'')} key={i} onClick={()=>{I(i);J(focus+1)}}><Focus/>{tr(p.name)} {i+1}</button>)}
  {point&&<><Sl label={tr("影响半径")} min={Math.max(1,Math.ceil(Math.abs(point.dx)),Math.ceil(Math.abs(point.dy)))} max={Math.max(1600,Math.ceil(point.r))} value={Math.round(point.r)} unit="px" change={r=>draft('points',pts.map((p,i)=>selected===i?{...p,r}:p),'修改半径')} finish={()=>flush('修改半径')}/>
  {(['dx','dy'] as const).map((k,i)=><Sl key={k} label={tr(['水平位移','垂直位移'][i])} value={point[k]} min={-Math.floor(point.r)} max={Math.floor(point.r)} unit="px" change={v=>draft('points',pts.map((p,j)=>j===selected?{...p,[k]:v}:p),'控制点微调')} finish={()=>flush('控制点微调')}/>)}
  <button className="block" onClick={()=>{edit({points:pts.filter((_,i)=>i!==selected)},'移除控制点');I(0)}}><Trash2/>{tr("删除当前点")}</button></>}
  {pts.length>0&&<button className="block" onClick={()=>edit({points:[]},'清除形变')}>{tr("恢复原始形态")}</button>}
 </>}

 {tool==='图层'&&<>
  <h2>{tr("图层合成")}</h2>
  <div className="line"><input aria-label={tr("选取填充色")} type="color" value={color} onChange={e=>K(e.target.value)}/><button disabled={!hasMask(mask)} onClick={()=>act('fill','颜色填充',{color})}>{tr("添加填充")}</button><button disabled={!hasMask(mask)} onClick={()=>patch.current?.click()}>{tr("导入补丁")}</button></div>
  {!hasMask(mask)&&<button className="block" onClick={()=>go('蒙版')}><Brush/>{tr("建立选区")}</button>}
  <h3>{tr("合成顺序")}</h3>
  {[...layers].reverse().map((l:any,j)=>{
    const i=layers.length-j-1
    const alter=(v:any)=>layers.map((a:any,k:number)=>k===i?{...a,...v}:a)
    const swap=(k:number)=>{const copy=[...layers];[copy[k],copy[i]]=[copy[i],copy[k]];edit({layers:copy},'图层排序')}
    return <div className="layer" key={i}>
      <div className="line"><button onClick={()=>edit({layers:alter({enabled:!l.enabled})},'切换图层')}>{l.enabled?<Eye/>:<EyeOff/>}{tr(l.name)}</button>
       <button title={tr("删除图层")} onClick={()=>edit({layers:layers.filter((_:any,k:number)=>k!==i)},'删除图层')}><Trash2/></button></div>
      <div className="line"><select aria-label={tr("混合模式")} value={l.mode} onChange={e=>edit({layers:alter({mode:e.target.value})},'混合模式')}><option value="normal">{tr("正常")}</option><option value="screen">{tr("滤色")}</option><option value="multiply">{tr("正片叠底")}</option></select>
       <button disabled={!j} title={tr("上移")} onClick={()=>swap(i+1)}><ArrowUp/></button><button disabled={!i} title={tr("下移")} onClick={()=>swap(i-1)}><ArrowDown/></button></div>
      <Sl label={tr("不透明度")} unit="%" min={0} max={100} value={Math.round(l.opacity*100)} change={v=>draft('layers',alter({opacity:v/100}),'不透明度')} finish={()=>flush('不透明度')}/>
    </div>})}
   <div className="line"><span>{tr("显影底图")}</span><Lock/></div>
   <button className="block" onClick={()=>Y(!diff)}>{tr(diff?'关闭差异图':'查看局部变化 ×4')}</button>
 </>}
 {tool==='暗房'&&<>
   <h2>{ct('显影与配方','Development')}</h2>
   {meta.raw&&<label className="rtChoice"><span>{ct('查看参考','View reference')}</span>
     <select aria-label={ct('查看参考','View reference')} value={reference} onChange={e=>{setReference(e.target.value);C(false)}}>
       <option value="">{ct('当前成片','Current edit')}</option>
       <option value="standard">{ct('标准显影','Standard')}</option>
       <option value="neutral">{ct('中性显影','Neutral')}</option>
       <option value="unclipped">Unclipped</option>
     </select></label>}
   <Recipes key={meta.id} doc={doc} save={(v,l)=>{setReference('');saveRT(v,l)}} output={()=>output('pp3')} report={E}/>
   {meta.raw&&<SensorHighlights key={meta.id} id={meta.id}/>}
   <h3>{tr("照片信息")}</h3>
   {Object.entries({'图像尺寸':meta.w+' × '+meta.h,'相机':meta.info.camera,'LibRaw':meta.info.libraw,'传感器宽度':meta.info.sizes?.raw_width,'传感器高度':meta.info.sizes?.raw_height,'黑电平':meta.info.black?.join(' / '),'白电平':meta.info.white}).filter(([k,v])=>!!v).map(([k,v])=><div className="line" key={k}><span>{tr(k)}</span><span>{v}</span></div>)}
 </>}
 {tool==='历史'&&<>
   <h2>{tr("版本历史")}</h2>
   {history.map(r=><button key={r.id} className={'revision '+(doc.head===r.id?'selected':'')} onClick={()=>act('goto','切换版本',{target:r.id})}><span>{tr(r.title)}<small>{new Date(r.at*1000).toLocaleTimeString()} · {tr(r.author==='agent'?'Agent':r.author==='user'?'手动':'原片')}</small></span>{doc.head===r.id?<Check/>:<Undo2/>}</button>)}
   <button className="block" onClick={()=>act('reset','恢复初始照片')}>{tr("还原初始状态")}</button>
 </>}
 </>
 return <>{notices}<main hidden={promptOpen} inert={promptOpen} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!job)upload(e.dataTransfer.files)}}>
 <div className="studioTop">{head}
   <EditStatus docs={allDocs} items={queue.items} current={meta.id} choose={choosePhoto} disabled={!!job}/>
 </div>
 <div className="work">
   <nav>{tools.map(name=>{
     const Icon=icons[name]
     return <button key={name} ref={name==='系统提示词'?promptButton:undefined} aria-pressed={tool===name} aria-label={tr(name)} title={tr(name)} onClick={()=>go(name)}>
       <Icon/>{tr(name==='系统提示词'?'提示词':name==='智能面板'&&lang==='en'?'智能':name)}
     </button>
   })}</nav>
   <section className="viewer" ref={viewer}>
    {doc.rtError&&<div className="rtFailure" role="alert">{doc.rtError}
      <button onClick={()=>refreshQuality(meta.id,doc.head,true)}>{ct('重试显影','Retry development')}</button>
      <button onClick={()=>act('undo','撤销')}>{tr('撤销')}</button>
    </div>}
    <Canvas reference={tool==='暗房'?reference:''} proof={proof} onSample={samplePhoto} canvas={canvas} frame={frame} renderScenes={scale=>tool==='智能面板'&&pins&&scenes.filter(v=>v.overlay).map(v=>interactive(v,scale))} vectors={vectors} warpDiff={!!plan&&warpDiff} region={region} key={meta.id} doc={doc} act={act} tool={tool} mode={mode} overlay={overlay} size={size} showDiff={diff} selected={selected} select={I} prompts={prompts} setPrompts={G} focus={focus} compare={compare} setCompare={C} buttons={zoom} report={E} hist={H} busy={!!job} patch={canvasPatch}/>
    <LiveStatus activity={live.activity} trial={!!frame}/>
   </section>
   <aside ref={inspector}><Bridge viewer={viewer} follow={live.follow} toggleFollow={live.toggle} doc={doc} key={meta.id+panelKey}
     tool={tool} person={person} point={selected}
     portrait={tool==='修形'?portrait:[]} applied={tool==='修形'?localChoices:[]} body={body}
     saving={!!job||!!Object.keys(preview).length}
     clearPreset={c=>setPortrait(old=>old===portrait?(c?old.filter(item=>item!==c):[]):old)}
     region={region} report={E} show={()=>{setPromptOpen(false);go('智能面板')}}/>
    <fieldset key={tool} disabled={!!job}
      onPointerDownCapture={({target})=>{
        const wheel=(target as Element).closest('.cmWheel,.cmCurve')
        const input=target instanceof HTMLInputElement&&target.type==='range'?target:wheel
        draggingSlider.current=input?{input,cancelled:false}:null
      }}
      onPointerUpCapture={()=>{draggingSlider.current=null}}
      onPointerCancel={()=>{if(draggingSlider.current)cancelScene();draggingSlider.current=null}}
      onBlur={e=>{if((e.target as Element)===draggingSlider.current?.input)draggingSlider.current=null}}>{panel}</fieldset></aside>
 </div>
 <footer>
  <button className="count" title={tr("打开本地图库")} onClick={()=>showLibrary(true)} disabled={!!job}><Grid2X2/><span>{tr("图库")}<small>{index+1} / {docs.length}</small></span></button>
  <button onClick={()=>cycle(-1)} disabled={!!job} title={tr("上一张")}><ChevronLeft/></button>
  <div className="strip" ref={strip}>{docs.map(row=><button key={row.id} className={row.id===meta.id?'picked':''} disabled={!!job} title={row.name} onClick={()=>choosePhoto(row.id)}>
    <img loading="lazy" src={'/api/thumb/'+row.id} alt={row.name}/>{row.raw&&<span>RAW</span>}
    <EditMark ticket={queue.items.get(row.id)}/></button>)}</div>
  <button onClick={()=>cycle(1)} disabled={!!job} title={tr("下一张")}><ChevronRight/></button>
  <div className="summary"><span>{meta.name}</span><small>{lang==='zh'?countLayers+' 图层 · '+countPins+' 控制点':countLayers+' layer'+(countLayers===1?'':'s')+' · '+countPins+' pin'+(countPins===1?'':'s')}{tr(s.protection?' · 已锁定':'')}</small></div>
 </footer>
 </main></>
}
createRoot(document.getElementById('root')!).render(<App/>)
