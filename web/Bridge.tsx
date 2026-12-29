import React,{useEffect,useState,useRef} from 'react'
import {ArrowUp,Check,LoaderCircle,PanelTop,Radio,RefreshCw,X} from 'lucide-react'
import {api,Doc,Tool} from './api'
import {lang,tr} from './i18n'
import {Region} from './Warp'
import {Scene} from './InteractiveCanvas'
import tone from '../examples/panels/tone.json'
import jaw from '../examples/panels/jaw.json'

type EventRow={id:string,kind:'edit'|'panel',prompt:string,preset:string,receipt:string,status:string}
const client=crypto.randomUUID()
const presetLabels:Record<string,string>={jaw:'收拢下颌',chin:'调整下巴',cheeks:'收窄面颊',soft:'柔和轮廓',lips:'饱满唇形',smile:'上扬嘴角',mouth:'收窄唇宽',waist:'收拢腰线',shoulders:'舒展肩线'}
const statusText:Record<string,string>={queued:'待领取',running:'处理中',failed:'未完成',done:'已完成',cancelled:'已取消',superseded:'已过期'}
type Props={follow:boolean,toggleFollow:()=>void,doc:Doc,tool:Tool,person:number,point:number,preset:string,region:Region|null,report:(s:string)=>void,show:()=>void}
export function Bridge({follow,toggleFollow,doc,tool,person,point,preset,region,report,show}:Props){
 const [text,write]=useState(''),[rows,load]=useState<EventRow[]>([]),[sending,send]=useState(false),[hidden,hide]=useState<string[]>([])
 const [bound,bind]=useState(false)
 const [expanded,toggle]=useState(false)
 const seq=useRef(0)
 const id=doc.meta.id
 const context={client,doc:id,rev:doc.rev,tool,lang,person,preset,point:doc.state.points[point]?point:null,
    region:region?[region.x,region.y,region.w,region.h]:null}
 useEffect(()=>{
   const ping=()=>{if(!document.hidden)api('bridge/context',context).catch(()=>{})}
   const t=setInterval(ping,30000)
   ping();document.addEventListener('visibilitychange',ping)
   return()=>{clearInterval(t);document.removeEventListener('visibilitychange',ping)}
 },[JSON.stringify(context)])
 async function refresh(){
   const n=++seq.current
   try{const data=await api('bridge/recent/'+id);if(seq.current===n)load(data)}catch{}
 }
 useEffect(()=>{
   refresh()
   const status=()=>api('bridge/connection').then(v=>bind(v.threadBound)).catch(()=>{})
   status()
   window.addEventListener('focus',status)
   const pull=()=>refresh()
   window.addEventListener('pc-inbox',pull)
   return()=>{window.removeEventListener('focus',status);window.removeEventListener('pc-inbox',pull);seq.current++}
 },[id])
 async function submit(kind:'edit'|'panel',prompt=text.trim()){
    if(sending||doc.paused)return
    send(true)
    api('bridge/connection').then(v=>bind(v.threadBound)).catch(()=>{})
    try{
       await api('bridge/submit',{...context,id:crypto.randomUUID(),kind,prompt})
       if(prompt===text.trim())write('');await refresh()
       if(kind==='panel')show()
    }catch(e:any){report(e.message)}finally{send(false)}
 }
 const items=rows.filter(x=>!hidden.includes(x.id))
 const label=(r:EventRow)=>r.kind==='panel'?tr('面板设计'):r.prompt||tr(presetLabels[r.preset]||r.preset)
 return <div className="bridge">
   <form onSubmit={e=>{e.preventDefault();submit('edit')}}>
     <input maxLength={1200} aria-label={tr('发给 Codex')} placeholder={doc.paused?tr('已接管'):preset?tr('继续调整')+' · '+tr(presetLabels[preset]||preset):tr('发给 Codex')} value={text} onChange={e=>write(e.target.value)}/>
     <button type="button" className="follow" title={tr(follow?'停止跟随 Codex':'跟随 Codex')} aria-label={tr('跟随 Codex')} aria-pressed={follow} onClick={toggleFollow}><Radio/></button>
     <button type="button" title={tr('生成智能面板')} aria-label={tr('生成智能面板')} onClick={()=>submit('panel')} disabled={sending||doc.paused}><PanelTop/></button>
     <button className="send" title={tr('发送')} aria-label={tr('发送')} disabled={sending||doc.paused||(!text.trim()&&!preset)}><ArrowUp/></button>
   </form>
   {!!items.length&&<div className="receipts" aria-live="polite">
    {items.slice(0,expanded?24:1).map((row,i)=>{
      const pending=['queued','running'].includes(row.status)
      const receipt=row.receipt==='designer_unavailable'?tr('请检查 Codex 登录'):row.receipt
      return <div className="receipt" key={row.id} data-status={row.status}>
        <button onClick={()=>toggle(!expanded)} aria-expanded={expanded} title={label(row)}>
          {row.status==='running'?<LoaderCircle className="spin"/>:row.status==='done'?<Check/>:null}
          <span>{tr(!bound&&row.kind==='edit'&&row.status==='queued'?'待 Codex 领取':statusText[row.status])}</span>
          <span>{receipt||label(row)}</span>
          {!i&&!expanded&&items.length>1&&<small>+{items.length-1}</small>}
        </button>
        {row.status==='failed'&&<button aria-label={tr('重试')} onClick={()=>submit(row.kind,row.prompt)}><RefreshCw/></button>}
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
 if(doc.panelText!==doc.state.panel)return []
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
 return {...doc.state,params:doc.state.custom?.params,...draft}
}
export function readField(doc:Doc,draft:any,key:string){
 const [target,prop]=address(key,current(doc,draft))
 return target[prop]
}
export function updateFields(doc:Doc,draft:any,patch:Record<string,number>){
 const state=current(doc,draft),out={...draft},dirty=new Set<string>()
 for(const [key,value] of Object.entries(patch)){
   const top=key.split('.')[0],group=top==='custom'?'params':top
   if(!dirty.has(group)){out[group]=structuredClone(state[group]);dirty.add(group)}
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
