import React,{useEffect,useState} from 'react'
import {api,Doc,Tool,panelKey} from './api'
import {lang} from './i18n'
import {Choice,fields,shortLabel,Side} from './portrait'

export type AxisValue={person:number,id:string,side:Side,value:number,version?:number}
export type AxisPreview='before'|'refit'|null
export type Available=Record<string,Side[]>
type Model={master:string,kind:'pose'|'face',people:Available[]}
const text=(zh:string,en:string)=>lang==='zh'?zh:en

// Fit once on entering Shape, never on slider events. Ignore a late reply
// after a document, model or developed master switch.
export function usePortraitModel(doc:Doc|null,tool:Tool,body:boolean){
 const [request,retry]=useState(0)
 const [data,set]=useState<{key:string,model?:Model,error?:string}>()
 const id=doc?.meta.id,master=doc?.state.master,kind=body?'pose':'face'
 const key=tool==='修形'&&master?[id,master,kind,request].join('/'):''
 useEffect(()=>{
   if(!key)return
   const ctrl=new AbortController()
   api('portrait-axes/'+id+'?kind='+kind,undefined,false,ctrl.signal).then((model:Model)=>{
     if(ctrl.signal.aborted)return
     if(model.master!==master||model.kind!==kind)throw Error(text('底图已更新','Image changed'))
     set({key,model})
   }).catch(e=>{if(!ctrl.signal.aborted)set({key,error:e.message})})
   return ()=>ctrl.abort()
 },[key])
 const current=data?.key===key?data:undefined
 return {model:current?.model,error:current?.error,retry:()=>retry(n=>n+1)}
}

type Recent={doc:string,rev:number,person:number,portrait:Choice[]}
export function useRecentPortrait(doc:Doc|null){
 const [recent,set]=useState<Recent>()
 const id=doc?.meta.id
 useEffect(()=>{
   set(undefined)
   if(!doc||!panelKey)return
   const key=panelKey,rev=doc.rev,ctrl=new AbortController()
   api('bridge/portrait-draft/'+id+'?rev='+rev,undefined,false,ctrl.signal).then(draft=>{
     if(key===panelKey&&!ctrl.signal.aborted&&draft?.portrait.length)set({...draft,doc:id,rev})
   }).catch(()=>{})
   return ()=>ctrl.abort()
 },[id,panelKey])
 const current=recent&&recent.doc===id&&recent.rev===doc?.rev?recent:undefined
 return {recent:current,dismiss:()=>set(undefined)}
}

export function DraftOffer({draft,person,body,available,values,apply,restore,dismiss}:{
 draft:Recent,person:number,body:boolean,available:Available,values:AxisValue[],
 apply:(v:AxisValue[])=>void,restore:(v:Choice[])=>void,dismiss:()=>void
}){
 if(person!==draft.person)return null
 let next=values,ready=true
 for(const choice of draft.portrait){
   const f=Object.values(fields).find(row=>row.group===choice.group&&row.label===choice.label)
   if(!f||f.body!==body||!choice.value)return null
   if(!available[f.id]?.includes(choice.side))ready=false
   if(f.single)next=next.filter(v=>v.person!==person||!fields[v.id]?.single||fields[v.id]?.group!==f.group)
   next=setAxis(next,{id:f.id,side:choice.side,value:choice.value,person})
 }
 return <div className="axisUpgrade">
   <div>{text('上次未发送','Unsent draft')} · {draft.portrait.map(c=>shortLabel(c)+' '+c.value).join(' · ')}</div>
   <div className="axisActions">
    <button onClick={()=>{if(ready)apply(next);else restore(draft.portrait);dismiss()}}>
     {ready?text('应用草稿','Apply draft'):text('恢复待发送','Restore draft')}</button>
    <button onClick={dismiss}>{text('忽略','Dismiss')}</button>
   </div>
 </div>
}

export function setAxis(values:AxisValue[],next:AxisValue){
 const match=(v:AxisValue)=>v.person===next.person&&v.id===next.id
 const keep=values.filter(v=>!match(v)||next.side!=='both'&&v.side!=='both'&&v.side!==next.side)
 const both=values.find(v=>match(v)&&v.side==='both')
 // Editing one side after a bilateral adjustment preserves the other side.
 if(both&&next.side!=='both')keep.push({...both,side:next.side==='left'?'right':'left'})
 if(next.value)keep.push(next)
 return keep
}

function Hold({label,active,disabled,onHold}:{label:string,active:boolean,disabled?:boolean,onHold:(held:boolean)=>void}){
 return <button aria-pressed={active} disabled={disabled}
   onPointerDown={e=>{if(e.button!==0)return;e.currentTarget.setPointerCapture(e.pointerId);onHold(true)}}
   onLostPointerCapture={()=>onHold(false)} onPointerCancel={()=>onHold(false)} onBlur={()=>onHold(false)}
   onKeyDown={e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();onHold(true)}}}
   onKeyUp={e=>{if(e.key===' '||e.key==='Enter')onHold(false)}}>{label}</button>
}


type Status=ReturnType<typeof usePortraitModel>&{
 person:number,choose:(n:number)=>void,body:boolean,changed:number,legacy:number,
 comparing:AxisPreview,compare:(v:AxisPreview)=>void,refit:()=>void,reset:()=>void}
export function PortraitStatus({person,choose,body,changed,legacy,comparing,compare,reset,refit,model,error,retry}:Status){
 const count=model?.people.length??0
 const n=Object.keys(model?.people[person]??{}).length
 const status=error?text('定位失败，可发给 Codex','Detection failed. Send to Codex.'):
   !model?text('正在定位'+(body?'身体':'五官')+'…','Locating landmarks…'):
   !count?text(body?'未检测到身体':'未检测到人脸',body?'No pose found':'No face found'):
   !n?text('当前角度建议发给 Codex','Send this view to Codex'):
   text('可直接调节 '+n+' 项',n+' adjustments ready')
 useEffect(()=>{
   const release=()=>compare(null)
   window.addEventListener('blur',release)
   return ()=>{window.removeEventListener('blur',release);release()}
 },[person,body,compare,legacy])
 return <div className="portraitSwitch">
   <div className="axisStatus">
    <span role="status" title={error}>{status}</span>
    {error&&<button onClick={retry}>{text('重试','Retry')}</button>}
    {count>1&&<select aria-label={text('选择人物','Subject')} value={person} onChange={e=>choose(+e.target.value)}>
      {model?.people.map((_,i)=><option key={i} value={i}>{text('人物 ','Person ')}{i+1}</option>)}
    </select>}
   </div>
   {legacy>0&&<div className="axisUpgrade">
    <div>{text('可更新 '+legacy+' 项旧版直调，保留原数值',legacy+' legacy edits at the same values')}</div>
    <div className="axisActions">
     <Hold label={text('按住预览新版','Hold to preview')} active={comparing==='refit'} onHold={b=>compare(b?'refit':null)}/>
     <button onClick={refit}>{text('应用新版','Apply new curves')}</button>
    </div>
   </div>}
   <div className="axisActions">
    <Hold label={text('按住对比','Hold to compare')} active={comparing==='before'} disabled={!changed}
      onHold={b=>compare(b?'before':null)}/>
    <button disabled={!changed} onClick={reset}>{body?text('重置此人美体','Reset body'):text('重置此人修形','Reset portrait')}</button>
   </div>
 </div>
}
