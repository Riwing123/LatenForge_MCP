import {tr} from './i18n'
import React from 'react'
export function Sl({label,value,min=-100,max=100,step=1,change,unit='',finish,reset,track,numeric=false}:{numeric?:boolean,track?:string,label:string,value:number,min?:number,max?:number,step?:number,unit?:string,change:(v:number)=>void,finish?:()=>void,reset?:number}){
 const [editing,setEditing]=React.useState(false)
 const percent=(v:number)=>(v-min)/(max-min)*100,neutral=Math.max(min,Math.min(max,reset??Math.max(0,min))),origin=percent(neutral)
 function commit(v:number){
   setEditing(false)
   if(!Number.isFinite(v))return
   const rounded=+(Math.round((v-min)/step)*step+min).toFixed(6)
   const next=Math.max(min,Math.min(max,rounded))
   if(next!==value){change(next);finish?.()}
 }
 return <label className="slider" onDoubleClick={()=>{change(neutral);finish?.()}}>
   <span>{tr(label)}</span>
   {editing?<input className="cmNumeric" type="number" autoFocus aria-label={tr(label)+' #'} {...{min,max,step}} defaultValue={+value.toFixed(3)}
     onDoubleClick={e=>e.stopPropagation()} onFocus={e=>e.target.select()} onBlur={e=>commit(e.currentTarget.valueAsNumber)}
     onKeyDown={e=>{e.stopPropagation()
       if(e.key==='Enter')e.currentTarget.blur()
       if(e.key==='Escape'){e.currentTarget.value='';e.currentTarget.blur()}
     }}/>:
    <output tabIndex={numeric?0:undefined} onClick={numeric?e=>{e.preventDefault();setEditing(true)}:undefined}
       onKeyDown={numeric?e=>{if(e.key==='Enter'){e.preventDefault();setEditing(true)}}:undefined}>
       {value>0&&min<0?'+':''}{+value.toFixed(2)}{unit&&' '+unit}</output>}
   <div className="range"><i style={{background:track}}/><b style={{display:track?'none':undefined,left:Math.min(percent(value),origin)+'%',width:Math.abs(percent(value)-origin)+'%'}}/>
   <input type="range" aria-label={tr(label)} value={value} min={min} max={max} step={step}
      // Chromium can emit the new range's input before blurring the old one.
      // Finish the old focus change before the native thumb takes the pointer.
      onPointerDown={e=>e.currentTarget.focus({preventScroll:true})}
      onChange={e=>change(+e.target.value)} onKeyUp={()=>finish?.()} onPointerUp={()=>finish?.()} onBlur={()=>finish?.()}/></div>
 </label>
}
