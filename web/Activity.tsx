import React,{useEffect,useRef,useState} from 'react'
import {Check,LoaderCircle,TriangleAlert,X} from 'lucide-react'
import {tr} from './i18n'
import {panelKey} from './api'

export type Frame={token:string,head:number,rev:number,rect:[number,number,number,number]|null}
type Step={title:string,status:'running'|'done'|'failed'|'cancelled',ttl:number,completed?:number,total?:number}
type Activity={doc:string,received:number,focus?:boolean,stage?:Step,operation?:Step&{action:string,preview?:Frame}}
const actions:Record<string,string>={
 import:'导入原片',view:'检查画面',landmarks:'定位关键点',raw:'读取 RAW',edit:'调整参数',
 stroke:'手工修正',strokes:'手工修正',segment:'生成选区',refine:'优化边缘',matte:'精细抠图',clear_mask:'清空选区',
 design:'局部修形',preset:'人像预设',film:'胶片模拟',develop:'显影',prepare:'准备局部编辑',
 patch:'导入补丁',fill:'添加填充',protect:'锁定选区内的像素',custom:'本地算法',ui:'智能面板',
 export:'导出',undo:'撤销',redo:'重做',goto:'切换版本',reset:'还原初始状态'
}
const states={running:'处理中',done:'已完成',failed:'未完成',cancelled:'已取消'}

// One subscription per tab, shared with document updates. A focus suggestion
// can be declined locally even if the server saw an earlier idle state.
export function useActivity(id:string,blocked:boolean,editing:Set<string>){
 const [follow,setFollow]=useState(()=>sessionStorage.getItem('forge.follow')!=='0')
 const [activity,set]=useState<Activity>()
 const socket=useRef<WebSocket|null>(null),pointer=useRef(false)
 const state=useRef({id,blocked,follow,editing})
 state.current={id,blocked,follow,editing}
 function available(){
   return state.current.follow&&!state.current.blocked&&!pointer.current&&
     !document.querySelector<HTMLInputElement>('.bridge input')?.value&&
     !document.activeElement?.matches('textarea,input:not([type=range]),[contenteditable=true]')
 }
 function watch(){
   const ws=socket.current
   if(ws?.readyState===WebSocket.OPEN)ws.send(JSON.stringify({
     event:'watch',panel:panelKey,doc:state.current.id,follow:state.current.follow&&!state.current.blocked,visible:!document.hidden
   }))
 }
 useEffect(watch,[id,blocked,follow])
 useEffect(()=>{
   const down=()=>{pointer.current=true},up=()=>{pointer.current=false}
   const rebind=()=>{set(undefined);watch()}
   window.addEventListener('pc-panel',rebind)
   window.addEventListener('pointerdown',down,true)
   window.addEventListener('pointerup',up,true)
   window.addEventListener('pointercancel',up,true)
   window.addEventListener('blur',up)
   document.addEventListener('visibilitychange',watch)
   return()=>{
     window.removeEventListener('pc-panel',rebind)
     window.removeEventListener('pointerdown',down,true)
     window.removeEventListener('pointerup',up,true)
     window.removeEventListener('pointercancel',up,true)
     window.removeEventListener('blur',up)
     document.removeEventListener('visibilitychange',watch)
   }
 },[])
 function connect(ws:WebSocket|null){
   socket.current=ws
   if(ws)watch()
   else set(undefined)
 }
 function receive(next:Activity,open:(id:string,canSwitch:()=>boolean)=>void){
   if(next.doc&&state.current.id!==next.doc){
     // A background request can inspect or render a photo after the user
     // has moved on to another one. Keep the user's selection in that case.
     const canSwitch=()=>!state.current.editing.has(next.doc)&&available()
     if(!next.focus||!canSwitch())return
     open(next.doc,canSwitch)
   }
   if(!next.doc&&!available())return
   set({...next,received:performance.now()})
 }
 useEffect(()=>{
   if(!activity)return
   const timers=(['operation','stage'] as const).map(k=>{
     const item=activity[k]
     if(item)return window.setTimeout(()=>set(a=>a?.[k]===item?{...a,[k]:undefined}:a),activity.received+item.ttl-performance.now())
   })
   return()=>timers.forEach(t=>clearTimeout(t))
 },[activity])
 function toggle(){
   sessionStorage.setItem('forge.follow',follow?'0':'1')
   setFollow(!follow)
 }
 return {connect,receive,follow,toggle,activity:activity?.doc&&activity.doc!==id?undefined:activity}
}

export function LiveStatus({activity,trial}:{activity?:Activity,trial?:boolean}){
 const op=activity?.operation,stage=activity?.stage
 if(!op&&!stage)return null
 const title=op&&(op.title&&op.title!==op.action?tr(op.title):tr(actions[op.action]||'正在处理'))
 const step=op&&['failed','cancelled'].includes(op.status)?op:stage||op!
 const state=step.status
 const Icon={running:LoaderCircle,done:Check,failed:TriangleAlert,cancelled:X}[state]
 const text=[stage?.title,trial?tr('试调预览'):title].filter(Boolean).join(' · ')
 return <div className="liveStatus" data-status={state} role="status" aria-live="polite">
    <Icon size={15} aria-label={tr(states[state])}/><b>Codex</b>
    <span title={text}>{text}</span>
    {step.total!=null&&<small>{step.completed} / {step.total}</small>}
    {state==='running'&&<progress aria-label={tr('任务进度')} value={step.completed} max={step.total}/>}
 </div>
}
