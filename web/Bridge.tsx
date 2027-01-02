import React,{useEffect,useState,useRef} from 'react'
import {createPortal} from 'react-dom'
import {ArrowUp,Check,Info,LoaderCircle,PanelTop,Radio,RefreshCw,X} from 'lucide-react'
import {api,Doc,panelKey,Tool} from './api'
import {lang,tr} from './i18n'
import {Choice,describe,firstPreset,legacy,shortLabel} from './portrait'
import {Region} from './Warp'
import {Scene} from './InteractiveCanvas'
import tone from '../examples/panels/tone.json'
import jaw from '../examples/panels/jaw.json'

type EventRow={id:string,kind:'edit'|'panel',prompt:string,preset:string,portrait?:Choice[],portraitModel?:'face'|'pose',receipt:string,status:string,rev:number,person:number,tool:Tool,point:number|null,region:number[]|null}
const client=crypto.randomUUID()
// Send the complete ID. Never resolve a truncated UUID against pending edits.
function editId(){
 const alphabet='0123456789ABCDEFGHJKMNPQRSTVWXYZ'
 return 'LF-'+Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>alphabet[b&31]).join('')
}
const statusText:Record<string,string>={queued:'待领取',running:'处理中',failed:'未完成',done:'已完成',cancelled:'已取消',superseded:'已过期'}
const failures:Record<string,string>={
 codex_queue_failed:'无法投递到当前对话，请检查 Codex CLI 后重试',
 designer_unavailable:'请检查 Codex 登录',codex_unavailable:'无法启动 Codex，请检查登录和 CLI',
 codex_wake_failed:'未能唤醒对话，请重试',codex_unclaimed:'Codex 未领取请求，请重试',
 codex_timeout:'等待 Codex 超时，请重试',photo_changed:'照片已更新，请重新发送'
}
function portraitMessage(bound:boolean|null){
 const zh=lang==='zh'
 if(bound===false&&panelKey)return zh?'对话已断开。请在 Codex 对话中重新打开面板，再发送选择。':'Reconnect by reopening this panel in Codex before sending.'
 if(bound===false)return zh?'当前未绑定对话，点击「发送」只会排队。请从 Codex 对话打开面板，让 Codex 定制处理方案。':'No chat is linked. Send only queues your request. Open this panel in a Codex chat for a tailored edit.'
 return zh?'此处定位不足，发送后由 Codex 根据照片处理。':'This region needs review. Send to Codex for a tailored edit.'
}
function PortraitNotice({choices,bound}:{choices:Choice[],bound:boolean|null}){
 const previous=useRef(choices)
 const [picked,pick]=useState<Choice>()
 useEffect(()=>{
   // An intensity change or returning to Shape should not repeat the notice.
   const contains=(list:Choice[],c:Choice)=>list.some(p=>p.group===c.group&&p.label===c.label&&p.side===c.side)
   const added=choices.find(c=>!contains(previous.current,c))
   previous.current=choices
   if(added)pick(added)
   else if(picked&&!contains(choices,picked))pick(undefined)
 },[choices,picked])
 useEffect(()=>{
   if(!picked)return
   const t=setTimeout(()=>pick(undefined),5500)
   const close=(e:KeyboardEvent)=>{if(e.key==='Escape')pick(undefined)}
   window.addEventListener('keydown',close)
   return()=>{clearTimeout(t);window.removeEventListener('keydown',close)}
 },[picked])
 if(!picked)return null
 const label=shortLabel(picked)
 return <div className="portraitNotice" role="status" aria-live="polite">
   <Info/><div><strong>{lang==='zh'?'「'+label+'」待发送':label+' · Pending'}</strong>{portraitMessage(bound)}</div>
   <button type="button" aria-label={tr('关闭提示')} onClick={()=>pick(undefined)}><X/></button>
 </div>
}

type Props={viewer:React.RefObject<HTMLElement|null>,follow:boolean,toggleFollow:()=>void,doc:Doc,tool:Tool,person:number,point:number,portrait:Choice[],applied:Choice[],body:boolean,saving:boolean,clearPreset:(c?:Choice)=>void,region:Region|null,report:(s:string)=>void,show:()=>void}
export function Bridge({viewer,follow,toggleFollow,doc,tool,person,point,portrait,applied,body,saving,clearPreset,region,report,show}:Props){
 const [text,write]=useState(''),[rows,load]=useState<EventRow[]>([]),[sending,send]=useState(false),[hidden,hide]=useState<string[]>([])
 const [bound,bind]=useState<boolean|null>(null)
 const [expanded,toggle]=useState(false)
 const seq=useRef(0)
 const id=doc.meta.id
 const preset=firstPreset(portrait)
 const context={client,doc:id,rev:doc.rev,tool,lang,person,preset,portrait,point:doc.state.points[point]?point:null,
    region:region?[region.x,region.y,region.w,region.h]:null}
 useEffect(()=>{
   const key=panelKey
   const ping=()=>{if(!document.hidden&&key===panelKey)api('bridge/context',context).catch(()=>{})}
   const t=setInterval(ping,30000)
   const initial=setTimeout(ping,120)
   document.addEventListener('visibilitychange',ping)
   return()=>{clearTimeout(initial);clearInterval(t);document.removeEventListener('visibilitychange',ping)}
 },[JSON.stringify(context)])
 async function refresh(){
   const n=++seq.current
   try{const data=await api('bridge/recent/'+id);if(seq.current===n)load(data)}catch{}
 }
 useEffect(()=>{
   const status=()=>{
     const key=panelKey
     api('bridge/connection').then(v=>{if(key===panelKey)bind(v.threadBound)}).catch(()=>{if(key===panelKey)bind(false)})
   }
   status()
   refresh()
   window.addEventListener('focus',status)
   const pull=()=>{status();refresh()}
   window.addEventListener('pc-inbox',pull)
   return()=>{window.removeEventListener('focus',status);window.removeEventListener('pc-inbox',pull);seq.current++}
 },[id,doc.rev])
 const busy=rows.some(r=>r.kind==='edit'&&r.rev===doc.rev&&['queued','running'].includes(r.status))
 const disconnected=!!panelKey&&!bound
 const blocked=sending||doc.paused||saving
 // Typed instructions alone stand on their own. The backend snapshots the
 // actual current axes separately, even if none were selected for refinement.
 const optimize=applied.length>0&&!text.trim()&&!portrait.length
 async function submit(kind:'edit'|'panel',retry?:EventRow){
    if(blocked||(kind==='edit'&&(busy||disconnected)))return
    const prompt=retry?retry.prompt:text.trim()
    const selection=retry?{tool:retry.tool,preset:retry.preset,portrait:retry.portrait||[],person:retry.person,point:retry.point,region:retry.region}:
       optimize?{preset:firstPreset(applied),portrait:applied}:{}
    send(true)
    try{
       const portraitModel=retry?retry.portraitModel:
         tool==='修形'&&kind==='edit'?(body?'pose':'face'):undefined
       await api('bridge/submit',{...context,...selection,portraitModel,...(kind==='panel'?{portrait:[],preset:''}:{}),id:kind==='edit'?editId():crypto.randomUUID(),kind,prompt})
       if(!retry){
          write(old=>old.trim()===prompt?'':old)
          if(kind==='edit'&&preset)clearPreset()
       }
       await refresh()
       if(kind==='panel')show()
    }catch(e:any){report(e.message);window.dispatchEvent(new Event('pc-inbox'))}finally{send(false)}
 }
 const items=rows.filter(x=>!hidden.includes(x.id))
 const label=(r:EventRow)=>r.kind==='panel'?tr('面板设计'):r.prompt||r.portrait?.map(describe).join(' · ')||tr(legacy[r.preset]||r.preset)
 return <div className="bridge">
   {tool==='修形'&&viewer.current&&createPortal(<PortraitNotice choices={portrait} bound={bound}/>,viewer.current)}
   <div className="bridgeState" role="status" data-bound={!!bound}>
     <span>{tr(bound===null?'正在连接':bound?(panelKey?'已绑定当前对话':'已绑定指定对话'):panelKey?'对话已断开，请重新打开面板':'未绑定对话 · 仅排队')}</span>
     {preset&&<button type="button" aria-label={tr('取消选择')} title={portrait.map(describe).join('\n')} onClick={()=>clearPreset()}>
       {portrait.length===1?shortLabel(portrait[0]):lang==='zh'?'已选 '+portrait.length+' 项':portrait.length+' edits'}<X/>
     </button>}
   </div>
   {portrait.length>1&&<div className="portraitSummary">
    {portrait.map(c=><button type="button" key={c.group+c.label+c.side} title={describe(c)} aria-label={tr('取消选择')+' '+describe(c)}
      onClick={()=>clearPreset(c)}>{shortLabel(c)} {c.value}<X/></button>)}
   </div>}
   {tool==='修形'&&<div className="portraitSendHint">
    {lang==='zh'?(saving?'正在保存调整…':portrait.length?'发送后处理待选项目，保留已调效果':optimize?'已调 '+applied.length+' 项 · 发送给 Codex 进一步优化':'直接输入想法，由 Codex 按图设计'):
     (saving?'Saving…':portrait.length?'Send pending items to Codex':optimize?'Send to refine '+applied.length+' edits':'Describe an edit for Codex')}
   </div>}
   <form onSubmit={e=>{e.preventDefault();submit('edit')}}>
     <input maxLength={1200} aria-label={tr('发给 Codex')} placeholder={doc.paused?tr('已接管'):preset?tr('补充要求（可选）'):tr('发给 Codex')} value={text} onChange={e=>write(e.target.value)}/>
     <button type="button" className="follow" title={tr(follow?'停止跟随 Codex':'跟随 Codex')} aria-label={tr('跟随 Codex')} aria-pressed={follow} onClick={toggleFollow}><Radio/></button>
     <button type="button" title={tr('生成智能面板')+' · '+tr('用 + 组合双轴，逗号分隔控件')} aria-label={tr('生成智能面板')} onClick={()=>submit('panel')} disabled={sending||doc.paused}><PanelTop/></button>
     <button className="send" title={tr('发送')} aria-label={tr('发送')} disabled={blocked||busy||disconnected||(!text.trim()&&!preset&&!optimize)}><ArrowUp/></button>
   </form>
   {!!items.length&&<div className="receipts" aria-live="polite">
    {items.slice(0,expanded?24:1).map((row,i)=>{
      const pending=['queued','running'].includes(row.status)
      const receipt=Object.hasOwn(failures,row.receipt)?tr(failures[row.receipt]):row.receipt
      return <div className="receipt" key={row.id} data-status={row.status}>
        <button onClick={()=>toggle(!expanded)} aria-expanded={expanded} title={receipt||label(row)}>
          {row.status==='running'?<LoaderCircle className="spin"/>:row.status==='done'?<Check/>:null}
          <span>{tr(row.kind==='edit'&&row.status==='queued'?'待 Codex 领取':statusText[row.status])}</span>
          <span>{receipt||label(row)}</span>
          {!i&&!expanded&&items.length>1&&<small>+{items.length-1}</small>}
        </button>
        {row.status==='failed'&&row.rev===doc.rev&&<button aria-label={tr('重试')} disabled={blocked||(row.kind==='edit'&&(busy||disconnected))} onClick={()=>submit(row.kind,row)}><RefreshCw/></button>}
        <button title={tr(pending?'取消请求':'隐藏回执')} onClick={async()=>{
          if(!pending){hide(v=>v.concat(row.id));return}
          try{await api('bridge/cancel/'+row.id,{});refresh()}catch(e:any){report(e.message)}
        }}><X/></button>
      </div>
    })}
   </div>}
 </div>
}

export function scenesFor(doc:Doc):Scene[]{
 if(doc.scenes.length)return doc.scenes
 if(doc.panelText!==doc.state.panel||doc.ui.some(b=>b.type==='Portrait'))return []
 // A generic exposure pad can break input-dependent subject separation.
 // Keep explicit layouts and all professional controls available.
 const operation=doc.state.custom
 if(operation&&operation.toneStage!=='after'&&doc.ui.some(b=>b.bind?.startsWith('custom.')))return []
 const ids=doc.state.warp?.controls.filter(c=>c.min<=-1&&c.max>=1.5).map(c=>c.id)
 if(ids&&['left','right','curve'].every(k=>ids.includes(k)))return [jaw as Scene]
 return doc.state.warp?[]:[tone as Scene]
}

function address(field:string,s:any):[any,string]{
 const [group,key,a,b,c]=field.split('.')
 if(group==='warp'){
   const ctl=s.warp.controls.find((v:any)=>v.id===key)
   return a==='pulls'?[ctl.pulls[Number(b)],c]:[ctl,'value']
 }
 if(group==='custom')return [s.params,key]
 if(group==='points'||group==='layers')return [s[group][Number(key)],a]
 return [s[group],key]
}
function current(doc:Doc,draft:any){
 return {...doc.state,params:doc.state.custom?.params,...draft,develop:{...doc.state.develop,...draft.develop}}
}
export function readField(doc:Doc,draft:any,key:string){
 const [target,prop]=address(key,current(doc,draft))
 return target[prop]
}
export function updateFields(doc:Doc,draft:any,patch:Record<string,number>){
 const state=current(doc,draft),out={...draft},dirty=new Set<string>()
 for(const [key,value] of Object.entries(patch)){
   const top=key.split('.')[0],group=top==='custom'?'params':top
   if(!dirty.has(group)){out[group]=structuredClone(group==='develop'?draft.develop||{}:state[group]);dirty.add(group)}
   const [target,prop]=address(key,out)
   target[prop]=value
   if(group==='warp')out.warp.enabled=true
 }
 for(const p of out.points||[]){
    p.r=Math.max(p.r,Math.abs(p.dx),Math.abs(p.dy))
    p.dx=Math.max(-p.r,Math.min(p.r,p.dx));p.dy=Math.max(-p.r,Math.min(p.r,p.dy))
 }
 return out
}
