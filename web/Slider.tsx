import {tr} from './i18n'
import React from 'react'
export function Sl({label,value,min=-100,max=100,step=1,change,unit='',finish}:{label:string,value:number,min?:number,max?:number,step?:number,unit?:string,change:(v:number)=>void,finish?:()=>void}){
 const percent=(v:number)=>(v-min)/(max-min)*100,origin=percent(Math.max(0,min))
 return <label className="slider" onDoubleClick={()=>{change(Math.max(0,min));finish?.()}}>
   <span>{tr(label)}</span><output>{value>0&&min<0?'+':''}{+value.toFixed(2)}{unit&&' '+unit}</output>
   <div className="range"><i/><b style={{left:Math.min(percent(value),origin)+'%',width:Math.abs(percent(value)-origin)+'%'}}/>
   <input type="range" aria-label={tr(label)} value={value} min={min} max={max} step={step} onChange={e=>change(+e.target.value)} onKeyUp={()=>finish?.()} onPointerUp={()=>finish?.()} onBlur={()=>finish?.()}/></div>
 </label>
}
