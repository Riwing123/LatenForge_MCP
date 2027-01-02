import {tr} from './i18n'
import React,{useState,useEffect} from 'react'
import {Eye,EyeOff,Orbit,Focus,Scan,Blend,Cpu,Check,X,Undo2} from 'lucide-react'
import {api} from './api'
import {Sl} from './Slider'

type Area={x:number,y:number,r:number,ry?:number|null,angle:number,name:string}
type Pull=Area&{dx:number,dy:number,power:number}
type Pin=Area&{core:number}
type Grid={asset:string,rect:[number,number,number,number]}
type Control={id:string,label:string,note:string,value:number,min:number,max:number,step:number,suggested:number,unit:string,pulls:Pull[],fields:Grid[]}
export type Warp={title:string,note:string,scope?:string,inverse:boolean,enabled:boolean,controls:Control[],pins:Pin[]}
export type Region={x:number,y:number,w:number,h:number}
type Props={plan:Warp,change:(p:Warp,label:string)=>void,save:(p:Warp,title:string)=>void,finish:(label:string)=>void,
 vectors:boolean,show:(on:boolean)=>void,difference:boolean,compare:()=>void,focus:(r:Region)=>void}

export function bounds(cs:Control[],pins:Pin[]=[]):Region{
 const rects=cs.flatMap(c=>[
   ...c.pulls.map(p=>[p.x-p.r,p.y-(p.ry||p.r),p.r*2,(p.ry||p.r)*2]),
   ...c.fields.map(f=>f.rect)
 ])
 for(const p of pins)rects.push([p.x-p.r,p.y-(p.ry||p.r),p.r*2,(p.ry||p.r)*2])
 const x=Math.min(...rects.map(r=>r[0])),y=Math.min(...rects.map(r=>r[1]))
 return {x,y,w:Math.max(...rects.map(r=>r[0]+r[2]))-x,h:Math.max(...rects.map(r=>r[1]+r[3]))-y}
}

export function WarpEditor({plan:p,change,finish,save,vectors,show,difference,compare,focus}:Props){
 const [detail,choose]=useState('')
 const changeAll=(apply:boolean)=>save({...p,enabled:true,controls:p.controls.map(c=>({...c,value:apply?c.suggested:0}))},apply?'采用方案建议':'归零方案位移')
 const replace=(c:Control,fields:Partial<Control>)=>({...p,controls:p.controls.map(row=>row===c?{...c,...fields}:row)})
 const total=p.controls.reduce((sum,c)=>sum+c.pulls.length,0)
 const fieldCount=p.controls.reduce((sum,c)=>sum+c.fields.length,0)
 const item=p.controls.find(c=>c.id===detail)
 const [anchor,A]=useState(0)
 const point=item?.pulls[anchor]
 const suggest=p.enabled&&p.controls.every(c=>c.value===c.suggested)
 return <div className="design">
  <div className="line"><strong title={p.note}>{tr(p.title)}</strong><button aria-pressed={p.enabled} title={tr(p.enabled?'停用方案':'启用方案')} onClick={()=>save({...p,enabled:!p.enabled},'切换方案')}>{p.enabled?<Eye/>:<EyeOff/>}</button></div>
  <div className="warpMeta">{total}{tr(" 锚点 · ")}{fieldCount}{tr(" 位移场 · ")}{p.pins.length}{tr(" 保护区")}{p.scope&&tr(p.inverse?' · 选区外':' · 选区内')}</div>
  <div className="options"><button className={'adopt '+(suggest?'selected':'')} onClick={()=>changeAll(true)}>{suggest&&<Check/>}{tr("采用建议")}</button>
    <button onClick={()=>changeAll(false)}><Undo2/>{tr("归零")}</button></div>
  {p.controls.map(c=><div className="warpSlider" key={c.id}>
    <Sl label={c.label} value={c.value} min={c.min} max={c.max} unit={c.unit} step={c.step} change={value=>change({...replace(c,{value}),enabled:true},c.label)} finish={()=>finish(c.label)}/>
    <button title={tr('定位 · ')+tr(c.label)} onClick={()=>{focus(bounds([c]));show(true);choose(c.id);A(0)}}><Focus/></button>
  </div>)}
  <div className="options">
    <button className={vectors?'selected':''} onClick={()=>{show(!vectors);if(!vectors)focus(bounds(p.controls,p.pins))}}><Orbit/>{tr(vectors?'隐藏布点':'查看布点')}</button>
    <button className={difference?'selected':''} onClick={compare}><Blend/>{tr(difference?'关闭差异':'方案差异')}</button>
  </div>
  <select className="anchorSelect" value={detail} aria-label={tr("编辑方案细节")} onChange={e=>{const k=e.target.value;choose(k);A(0);if(k){show(true);focus(bounds(p.controls.filter(c=>c.id===k)))}}}>
    <option value="">{tr("选择分项，微调锚点")}</option>
    {p.controls.map(c=><option key={c.id} value={c.id}>{tr(c.label)}</option>)}
  </select>
  {item&&<div className="anchor">
    {point&&<>
      <select aria-label={tr("选取锚点")} value={anchor} onChange={e=>{A(+e.target.value);show(true)}}>
        {item.pulls.map((t,i)=><option key={i} value={i}>{tr(t.name||'锚点 '+(i+1))}</option>)}
      </select>
      {(['dx','dy','r','ry','angle','power'] as const).map((k,i)=>{
        const name=['横向偏移','纵向偏移','水平半径','垂直半径','旋转角度','衰减指数'][i]
        const value=point[k]??point.r
        const lim=i<2?Math.max(20,Math.ceil(point.r*.8),Math.ceil(Math.abs(value))):i<4?Math.max(1000,Math.ceil(value)):i===4?Math.max(180,Math.abs(value)):8
        return <Sl key={k} label={name} value={value} min={i<2||i===4?-lim:1} max={lim} step={i<2?.25:1} unit={i===5?'':i===4?'°':'px'}
         change={v=>change(replace(item,{pulls:item.pulls.map((t,j)=>j===anchor?{...t,[k]:v}:t)}),name)}
         finish={()=>finish(name)}/>
      })}
    </>}
  </div>}
 </div>
}

export function Guides({plan:p,scale}:{plan:Warp,scale:number}){
 return <g className="guides" fill="none" strokeWidth={1.4/scale}>
   {p.pins.map((t,i)=><g key={i} transform={'translate('+t.x+' '+t.y+') rotate('+t.angle+')'} stroke="white">
     <ellipse rx={t.r} ry={t.ry||t.r} strokeDasharray={6/scale+' '+5/scale} opacity=".62"/>
     <ellipse rx={t.r*t.core} ry={(t.ry||t.r)*t.core} fill="#ffffff14"/>
   </g>)}
   {p.controls.map(c=><g key={c.id} stroke="#ff7045">
     {c.fields.map(({rect:[x,y,w,h]},i)=><rect x={x} y={y} width={w} height={h} key={i} strokeDasharray={5/scale+' '+5/scale}/>)}
     {c.pulls.map((t,i)=>{
       const v=p.enabled?c.value:0,x=t.x+t.dx*v,y=t.y+t.dy*v
       return <g key={i}>
         <ellipse cx={x} cy={y} rx={t.r} ry={t.ry||t.r} opacity=".6" transform={'rotate('+t.angle+' '+x+' '+y+')'}/>
         <circle cx={t.x} cy={t.y} r={4/scale} fill="#181818"/>
         <line x1={t.x} y1={t.y} x2={x} y2={y} strokeWidth={2/scale}/>
         <circle cx={x} cy={y} r={3/scale} fill="#ff7045"/>
       </g>
     })}
   </g>)}
 </g>
}
export function Compute(){
 const [open,toggle]=useState(false),[d,update]=useState<any>(null)
 useEffect(()=>{
    if(!open)return
    let active=true
    const load=()=>api('doctor').then(v=>{if(active)update(v)}).catch(()=>{})
    load()
    const timer=setInterval(load,1800)
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')toggle(false)}
    window.addEventListener('keydown',escape)
    return()=>{active=false;clearInterval(timer);window.removeEventListener('keydown',escape)}
 },[open])
 const gpu=d?.compute
 return <><button title={tr("计算设备")} aria-label={tr("计算设备")} onClick={()=>toggle(!open)}><Cpu/></button>
 {open&&<><div className="backdrop" onClick={()=>toggle(false)}/><div className="menu devices">
  <div className="line"><strong>{tr("计算设备")}</strong><button aria-label={tr("关闭设备信息")} onClick={()=>toggle(false)}><X/></button></div>
  {gpu?<><div className="hint">{tr(gpu.device||'等待首次渲染')}</div>
   <div className="line"><span>{tr("像素引擎")}</span><span>{tr(gpu.mode==='cpu'?'CPU':gpu.backend==='idle'?'尚未运行':gpu.backend)} {gpu.lastMs!=null&&gpu.lastMs+' ms'}</span></div>
   <div className="line"><span>{tr("底图显存缓存")}</span><span>{gpu.cachedMiB} MiB</span></div>
   {gpu.previewFrames>0&&<div className="line"><span>{tr("预览色彩转换")}</span><span>GPU · {gpu.previewMs} ms</span></div>}
    {gpu.previewLayers>0&&<div className="line"><span>{tr("预览图层合成")}</span><span>GPU · {gpu.previewLayerMs} ms</span></div>}
    {gpu.previewLayerFallback&&<p className="hint">{tr("预览图层合成")} · CPU · {gpu.previewLayerFallback}</p>}
   {gpu.previewFallback&&<p className="hint">{tr("预览使用 CPU")} · {gpu.previewFallback}</p>}
   {gpu.fallback&&<p className="hint">{gpu.fallback}</p>}
    {gpu.masks&&<>
      <div className="line"><span>{tr("蒙版缓存")}</span><span>{gpu.masks.cachedMiB} MiB · {gpu.masks.hits} {tr("命中")}</span></div>
      <div className="line"><span>{tr("蒙版图块")}</span><span>CPU {gpu.masks.cppTiles} · GPU {gpu.masks.gpuTiles}</span></div>
      {gpu.maskFallback&&<p className="hint">{gpu.maskFallback}</p>}
    </>}
   <div className="line"><span>RawTherapee {d.develop.version}</span><span>{d.develop.preview.active?'RT · '+d.develop.preview.lastMs+' ms':d.develop.available?'CLI':'—'}</span></div>
   {d.develop.preview.error&&<p className="hint">{d.develop.preview.error}</p>}
   <h3>{tr("推理 · 首选 ")}{d.inference.requested.toUpperCase()}</h3>
   {[['encoder','HQ-SAM 编码'],['decoder','HQ-SAM 解码'],['matte','ViTMatte']].map(([k,label])=>{
     const v=d.inference.sessions[k]
     return <React.Fragment key={k}><div className="line"><span>{tr(label)}</span><span>{tr(v?v.provider.replace('ExecutionProvider',''):'未加载')} {v?.lastMs!=null&&v.lastMs+' ms'}</span></div>{v?.fallback&&<p className="hint">{v.fallback}</p>}</React.Fragment>
   })}
  </>:<p>{tr("读取中…")}</p>}
 </div></>}
 </>
}
