import React,{useCallback,useEffect,useMemo,useRef,useState} from 'react'
import {Clock3,LoaderCircle} from 'lucide-react'
import {api,Meta,panelKey} from './api'
import {lang,tr} from './i18n'

type Ticket={doc:string,id:string,status:'queued'|'running'|'done',rev:number,unread:boolean}
type Queue=Map<string,Ticket>

// Keep this subscription above the document editor. Changing photos unmounts
// the prompt and receipt, but must not discard work on other photos.
export function useEditQueue(){
 const [items,setItems]=useState<Queue>(new Map())
 const timer=useRef(0),version=useRef(0)
 const editing=useMemo(()=>new Set([...items.values()].filter(t=>t.status!=='done').map(t=>t.doc)),[items])
 // The commit, receipt and photo updates often arrive in the same frame.
 // Coalesce them, and never replace a newer snapshot with a late response.
 const refresh=useCallback(()=>{
   if(timer.current)return
   const request=++version.current
   timer.current=window.setTimeout(async()=>{
     timer.current=0
     try{
       const {items}:{items:Ticket[]}=await api('bridge/overview')
       if(request===version.current)setItems(new Map(items.map(t=>[t.doc,t])))
     }catch{
       // Keep the last snapshot on a transient disconnect. Reconnect resyncs it.
     }
   },24)
 },[])
 useEffect(()=>{
   const rebind=()=>{setItems(new Map());refresh()}
   const visible=()=>{if(!document.hidden)refresh()}
   window.addEventListener('pc-panel',rebind)
   document.addEventListener('visibilitychange',visible)
   refresh()
   return()=>{
     clearTimeout(timer.current);timer.current=0;version.current++
     window.removeEventListener('pc-panel',rebind)
     document.removeEventListener('visibilitychange',visible)
   }
 },[refresh])

 // The caller keeps the snapshot from the click, even if a second result
 // arrives before the document finishes loading.
 const channel=panelKey
 async function seen(doc:string,rev:number){
   const ticket=items.get(doc)
   if(channel!==panelKey||!ticket?.unread||rev<=ticket.rev)return
   await api('bridge/seen/'+ticket.id,{})
   refresh()
 }
 return {items,editing,refresh,seen}
}

const label=(t:Ticket)=>tr(t.status==='queued'?'排队中':t.status==='running'?'处理中':'修图完成，点击查看')

export function EditMark({ticket}:{ticket?:Ticket}){
 if(!ticket)return null
 if(ticket.unread)return <i className="editUnread" role="img" aria-label={label(ticket)} title={label(ticket)}/>
 if(ticket.status==='done')return null
 return <i className="editPending" role="img" aria-label={label(ticket)} title={label(ticket)}>
   {ticket.status==='running'?<LoaderCircle className="spin"/>:<Clock3/>}
 </i>
}

type Props={docs:Meta[],items:Queue,current:string,choose:(id:string)=>void,disabled:boolean}
export function EditStatus({docs,items,current,choose,disabled}:Props){
 const active=Array.from(items.values()).filter(t=>t.status!=='done')
 if(!active.length)return null
 const names=new Map(docs.map(d=>[d.id,d.name]))
 return <div className="editStatus" role="status" aria-live="polite">
   <strong>Codex{active.length>1&&(lang==='zh'?' · '+active.length+' 张':' · '+active.length+' photos')}</strong>
   <div>{active.map(t=>{
     const name=names.get(t.doc)
     return <button key={t.id} data-status={t.status} aria-current={t.doc===current?'true':undefined}
       disabled={disabled} title={[label(t),name].filter(Boolean).join(' · ')} onClick={()=>choose(t.doc)}>
       {t.status==='running'?<LoaderCircle className="spin"/>:<Clock3/>}
       {label(t)}<span>{name}</span>
     </button>
   })}</div>
 </div>
}
