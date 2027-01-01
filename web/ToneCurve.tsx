import React,{useRef,useState} from 'react'
import {ChevronDown,RotateCcw} from 'lucide-react'
import {text as t} from './ColorSpace'

type Curve=[number,number][]
type Props={tabs:React.ReactNode,children:React.ReactNode,color:string,modified:boolean,curve:Curve,change:(points:Curve)=>void,save:(points:Curve)=>void,finish:()=>void,cancel:()=>void}
const diagonal:Curve=[[0,0],[1,1]]
const clamp=(x:number,lo:number,hi:number)=>Math.min(hi,Math.max(lo,x))
const code=(x:number)=>Math.round(x*255)

// UI guide between points. RT evaluates the actual image curve.
function path(points:Curve){
 const h=points.slice(1).map(([x],i)=>x-points[i][0])
 const slope=h.map((dx,i)=>(points[i+1][1]-points[i][1])/dx)
 const tangent=points.map((_,i)=>{
   if(i===0)return slope[0]
   if(i===points.length-1)return slope[i-1]
   const a=slope[i-1],b=slope[i]
   if(Math.min(a,b)<=0)return 0
   const wa=2*h[i]+h[i-1],wb=h[i]+2*h[i-1]
   return (wa+wb)/(wa/a+wb/b)
 })
 const xy=(x:number,y:number)=>x*256+','+(1-y)*176
 return 'M'+xy(...points[0])+h.map((dx,i)=>{
   const [x,y]=points[i],[nx,ny]=points[i+1]
   return ' C'+xy(x+dx/3,y+tangent[i]*dx/3)+' '+xy(nx-dx/3,ny-tangent[i+1]*dx/3)+' '+xy(nx,ny)
 }).join('')
}

export function ToneCurve({curve,change,save,finish,cancel,modified,tabs,color,children}:Props){
 const points=curve.length?curve:diagonal
 const [chosen,select]=useState(0)
 const active=Math.min(points.length-1,chosen)
 const dragging=useRef<number|null>(null)
 const [x,y]=points[active]
 function coords(e:React.PointerEvent<SVGSVGElement>){
   const box=e.currentTarget.getBoundingClientRect()
   return [clamp((e.clientX-box.left)/box.width,0,1),clamp(1-(e.clientY-box.top)/box.height,0,1)]
 }
 function moved(i:number,nx:number,ny:number):Curve{
   const lo=points[i-1],hi=points[i+1]
   if(!points[i])return points
   const dx=lo&&hi?Math.min(1/255,(hi[0]-lo[0])/2):0
   const px=lo&&hi?clamp(nx,lo[0]+dx,hi[0]-dx):points[i][0]
   return points.map((p,j)=>j===i?[px,clamp(ny,lo?.[1]??0,hi?.[1]??1)]:p)
 }
 function coordinate(axis:0|1,caption:string){
   const original=code(points[active][axis])
   return <label>{caption}<input type="number" min={0} max={255} step={1}
     key={active+'-'+axis+'-'+original} defaultValue={original} aria-label={t('曲线','Curve ')+caption}
     disabled={axis===0&&(!active||active===points.length-1)}
     onFocus={e=>e.target.select()}
     onKeyDown={e=>{
       e.stopPropagation()
       if(e.key==='Escape')e.currentTarget.value=String(original)
       if(e.key==='Enter'||e.key==='Escape')e.currentTarget.blur()
     }}
     onBlur={e=>{
       const v=e.target.valueAsNumber
       e.target.value=String(original)
       if(!Number.isFinite(v)||original===v)return
       const n=clamp(Math.round(v),0,255)/255
       save(moved(active,axis===0?n:x,axis===1?n:y))
     }}/>
   </label>
 }
 function start(e:React.PointerEvent<SVGSVGElement>){
   if(e.button!==0)return
   const [nx,ny]=coords(e)
   let i=points.findIndex(([u,v])=>Math.hypot((u-nx)*256,(v-ny)*176)<11)
   if(i<0){
     if(points.length>=32)return
     i=points.findIndex(([u])=>u>nx)
     if(i<=0||Math.min(nx-points[i-1][0],points[i][0]-nx)<1/255)return
     const next=points.slice()
     next.splice(i,0,[nx,clamp(ny,points[i-1][1],points[i][1])])
     change(next)
   }
   select(i)
   dragging.current=i
   e.currentTarget.setPointerCapture(e.pointerId)
 }
 function remove(i:number){
   if(!i||i>=points.length-1)return
   save(points.filter((_,j)=>j!==i));select(i-1)
 }
 return <details className="cmGroup" data-group="curve">
  <summary><ChevronDown/>{t('明度曲线','Luminance curve')}{modified&&<i/>}</summary>
  {tabs}
  <div className="cmSpread cmCoords">{coordinate(0,t('输入','Input'))}{coordinate(1,t('输出','Output'))}</div>
  <svg className="cmCurve" viewBox="0 0 256 176" preserveAspectRatio="none"
    aria-label={t('明度控制点','Luminance control points')} onPointerDown={start}
    onPointerMove={e=>{
      if(dragging.current===null||!e.currentTarget.hasPointerCapture(e.pointerId))return
      const [u,v]=coords(e);change(moved(dragging.current,u,v))
    }}
    onPointerCancel={()=>{dragging.current=null;cancel()}}
    onPointerUp={e=>{if(dragging.current!==null){dragging.current=null;e.currentTarget.releasePointerCapture(e.pointerId);finish()}}}>
   {[1,2,3].map(i=><path key={i} d={'M'+64*i+' 0v176 M0 '+44*i+'h256'} stroke="#343434"/>)}
   <path d="M0 176L256 0" stroke="#555" strokeDasharray="3 4"/>
   <path d={path(points)} stroke={color} fill="none" strokeWidth="1.6"/>
   {points.map(([u,v],i)=><circle key={i} cx={u*256} cy={(1-v)*176} r={i===active?5:4} stroke="#161616" strokeWidth={1.5}
     fill={i===active?'#ff794b':'#eee'} tabIndex={0} role="button" aria-label={t('曲线点 ','Point ')+(i+1)+' · '+code(u)+' → '+code(v)}
     onFocus={()=>select(i)} onKeyDown={e=>{
       if(!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Delete','Backspace'].includes(e.key))return
       e.preventDefault();e.stopPropagation()
       if(e.key==='Delete'||e.key==='Backspace'){remove(i);return}
       const delta=(e.shiftKey?5:1)/255
       change(moved(i,u+(e.key==='ArrowLeft'?-delta:e.key==='ArrowRight'?delta:0),v+(e.key==='ArrowDown'?-delta:e.key==='ArrowUp'?delta:0)))
     }} onKeyUp={e=>{if(e.key.startsWith('Arrow'))finish()}}/>)}
  </svg>
  <small className="cmCurveHelp">{t('单击添加，拖动调整，方向键微调。','Click to add. Drag or use arrow keys to adjust.')}</small>
  <div className="cmSpread"><button type="button" disabled={!active||active===points.length-1} onClick={()=>remove(active)}>{t('删除选中点','Delete point')}</button>
   <button type="button" onClick={()=>{select(0);save([])}} disabled={!curve.length}><RotateCcw/>{t('重置曲线','Reset curve')}</button></div>
  {children}
 </details>
}
