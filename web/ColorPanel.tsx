import React,{useEffect,useRef,useState} from 'react'
import {ChartNoAxesCombined,ChevronDown,LoaderCircle,Pipette,RotateCcw,ScanLine,X} from 'lucide-react'
import {Act,api,Doc} from './api'
import {CanvasSpace,ColorSpace,limits,Proof,text as t} from './ColorSpace'
import {Sl} from './Slider'

type Save=(patch:object,title:string)=>void
type Report={model:string,inkMax:number|null,histogram:number[][],deltaE00:{samples:number,p95:number,maximum:number},width:number,height:number,pixels:number,full:boolean,counts:Record<string,number>,profile:string,gamutMethod:string}
type Props={doc:Doc,act:Act,canvas:CanvasSpace,setCanvas:(q:CanvasSpace)=>void,proof:Proof,setProof:(q:Proof)=>void,save:Save,drafting:boolean,openRaw:()=>void}

type ColorSample={rgb16:number[]|null,cmyk:number[]|null,swatch:string,lab:number[],deltaE00:number,pixels:number,balance:{temp:number,tint:number}|null}

function Sampler({doc,proof,setProof,drafting,save}:Pick<Props,'doc'|'proof'|'setProof'|'drafting'|'save'>){
 const [radius,size]=useState(2)
 const [result,set]=useState<ColorSample>(),[error,fail]=useState('')
 const {spot,picking,space,intent,bpc}=proof
 const paper=proof.source==='proof'&&!!proof.paper
 useEffect(()=>{
   set(undefined);fail('')
   if(!spot||drafting)return
   const ctl=new AbortController()
   const timer=setTimeout(async()=>{
     try{
       const r=await api('color/'+doc.meta.id+'/sample',{x:spot[0],y:spot[1],head:doc.head,radius,space,intent,bpc,paper},false,ctl.signal)
       if(!ctl.signal.aborted)set(r)
     }catch(e:any){if(!ctl.signal.aborted)fail(e.message)}
   },120)
   return()=>{clearTimeout(timer);ctl.abort()}
 },[doc.meta.id,doc.visual,radius,space,intent,bpc,paper,spot,drafting])
 const wb=result?.balance
 return <section className="cmSample">
    <div className="cmSpread">
      <button type="button" aria-pressed={!!picking&&!proof.pickFor} onClick={()=>setProof({...proof,picking:!picking||!!proof.pickFor,pickFor:undefined})}><Pipette/>{t('颜色取样','Sample')}</button>
      <select aria-label={t('取样范围','Sample size')} value={radius} onChange={e=>size(Number(e.target.value))}>
       {[0,1,2,5,10].map(r=><option value={r} key={r}>{2*r+1} × {2*r+1}</option>)}
      </select>
      {spot&&<button type="button" aria-label={t('清除取样','Clear sample')} onClick={()=>setProof({...proof,picking:false,spot:undefined})}><X/></button>}
    </div>
    {picking&&!proof.pickFor&&<small>{t('点击照片中的一点。校正白平衡时，请选原本应为中性灰的位置。','Click the photo. For white balance, choose a neutral gray area.')}</small>}
    {spot&&result&&<>
      <div className="cmSpread"><span className="cmChip" style={{backgroundColor:result.swatch}} title={result.swatch}/><span>x {spot[0]} · y {spot[1]}</span><small>{result.pixels} px</small></div>
      <dl>
        {result.cmyk?<><dt>CMYK %</dt><dd>{result.cmyk.map(x=>x.toFixed(1)).join(' · ')}</dd></>:<><dt>RGB16</dt><dd>{result.rgb16?.join(' · ')}</dd></>}
        <dt>Lab D50</dt><dd>{result.lab.map(x=>x.toFixed(1)).join(' · ')}</dd>
        <dt>{t('转换色差','Output')} ΔE00</dt><dd>{result.deltaE00.toFixed(3)}</dd>
      </dl>
    </>}
    {spot&&!result&&!error&&<small role="status">{t('取样中…','Sampling…')}</small>}
    {error&&<small role="alert">{error}</small>}
 </section>
}

function Diagnostics({doc,proof,drafting}:{doc:Doc,proof:Proof,drafting:boolean}){
 const [mode,select]=useState(0),[report,set]=useState<Report>()
 const [error,fail]=useState(''),[running,work]=useState('')
 const controller=useRef<AbortController|null>(null)
 const {space,intent,bpc}=proof
 const dither=!!proof.dither&&proof.model!=='CMYK'
 async function inspect(full:boolean){
   controller.current?.abort()
   const ctl=controller.current=new AbortController()
   work(full?'full':'small');fail('')
   try{
     const result=await api('color/'+doc.meta.id,{head:doc.head,space,intent,bpc,full,dither},false,ctl.signal)
     if(!ctl.signal.aborted)set(result)
   }catch(e:any){if(!ctl.signal.aborted)fail(e.message)}
   finally{if(!ctl.signal.aborted)work('')}
 }
 useEffect(()=>{
   set(undefined);work('');fail('')
   if(drafting)return
   const timer=setTimeout(()=>inspect(false),350)
   return()=>{clearTimeout(timer);controller.current?.abort()}
 },[doc.meta.id,doc.visual,space,intent,bpc,drafting,dither])
 const lines=report?.histogram||[],peak=Math.max(1,...lines.flat())
 function rate(key:string){
   if(!report)return '—'
   const k=key+(proof.source==='clipping8'&&key!=='outOfGamut'?'8':'')
   const v=report.counts[k]/report.pixels*100
   return v>0&&v<.01?'<0.01%':v.toFixed(2)+'%'
 }
 const print=report?.model==='CMYK'||proof.model==='CMYK'
 useEffect(()=>{select(0)},[print])
 const choices=print?['CMYK','C','M','Y','K']:['RGB','R','G','B']
 return <div className="cmReport">
  <div className="cmSpread">
   <span title={report?.profile}>{report?report.width+' × '+report.height:t('预览统计','Preview')}</span>
   <div>{choices.map((x,i)=><button type="button" key={x} aria-pressed={i===mode} onClick={()=>select(i)}>{x}</button>)}</div>
  </div>
  <svg className="cmGraph" viewBox="0 0 255 72" preserveAspectRatio="none" aria-label={print?t('印刷 CMYK 直方图','Print CMYK histogram'):t('目标空间 RGB 直方图','Output RGB histogram')} role="img">
   {[64,127,191].map(x=><path key={x} d={'M'+x+' 0v72'} stroke="#454545" strokeDasharray="2 4"/>)}
   {lines.map((v,i)=>{
     const path=v.map((x,j)=>j+','+(70-68*Math.sqrt(x/peak))).join(' ')
     const color=(print?['#33c9ff','#ff67c1','#ffe275','#e0e0e0']:['#ff7668','#75d49a','#69a6ff'])[i]
     return mode===0||mode===i+1?<g key={i}><polygon points={'0,71 '+path+' 255,71'} fill={color} opacity=".22"/>
       <polyline points={path} stroke={color} strokeWidth="1" fill="none"/></g>:null
   })}
  </svg>
  {print&&<>
    <div className="cmSpread"><span>{t('峰值总墨量','Peak ink coverage')}</span><span>{report?.inkMax!=null?report.inkMax.toFixed(1)+'%':'—'}</span></div>
    <small>{t('直方图显示各色版。裁切统计基于 sRGB 校样。','Ink channels above. Clipping below is measured on the sRGB proof.')}</small>
  </>}
  <table><thead><tr><th>{proof.source==='clipping8'?'8 bit':'16 bit'} · {t('裁切','Clip')}</th><th>{t('暗部','Black')}</th><th>{t('高光','White')}</th></tr></thead>
   <tbody>{[['any',t('任一通道','Any')],['all',t('三通道','All')],['new',t('本次新增','Added')]].map(([k,n])=>
    <tr key={k}><th>{n}</th>{['Black','White'].map(f=><td key={f} title={report?.counts[k+f+(proof.source==='clipping8'?'8':'')].toLocaleString()}>{rate(k+f)}</td>)}</tr>)}</tbody>
  </table>
  <div className="cmSpread"><span>{report?.gamutMethod==='roundtrip'?t('超色域估计','Gamut estimate'):t('超出目标色域','Out of gamut')}</span><span>{rate('outOfGamut')}</span></div>
  {report&&<div className="cmSpread" title={t('工作空间与目标空间的采样色差，未测量屏幕。','Sampled output transform error. Display not measured.')+' n = '+report.deltaE00.samples}>
    <span>{t('转换色差','Output difference')} ΔE00 · P95</span><span>{report.deltaE00.p95.toFixed(2)}</span>
  </div>}
  <div className="cmSpread">
   <small role="status">{running?<><LoaderCircle className="spin"/>{running==='full'?t('全图统计中','Analyzing full size'):t('统计中','Analyzing')}</>:report?.full?t('原尺寸','Full size'):t('预览采样','Preview sample')}</small>
   <button type="button" className="cmAnalyze" disabled={!!running||drafting} onClick={()=>inspect(!report?.full)}>
    <ScanLine/>{report?.full?t('返回采样','Use preview'):t('全图分析','Full analysis')}</button>
  </div>
  <small>{t('新增按任一通道计算，与同底图、同构图的未调色版本比较。','Added counts any channel newly clipped versus the ungraded base at the same geometry.')}</small>
  {error&&<p role="alert">{error}</p>}
 </div>
}

function InputProfile({doc,act}:{doc:Doc,act:Act}){
 const applied=doc.color?.assigned||'original'
 const [space,choose]=useState(applied)
 const [expanded,show]=useState(false)
 const label=t('指定输入配置','Assign source profile')
 return <details className="cmAssign" onToggle={e=>show(e.currentTarget.open)}>
   <summary>{label}</summary>
   {expanded&&<>
     <small>{t('仅当原文件缺少或标错 ICC 时使用。按所选配置重新解释原始像素，颜色会改变。可撤销。','Reinterpret the original samples only if the profile is missing or incorrect. Colors may change. You can undo this.')}</small>
     <ColorSpace input value={{space,intent:'relative',bpc:false}} change={v=>v.space&&choose(v.space)}/>
     <button type="button" className="block" disabled={space===applied}
       onClick={()=>act('assign_profile',label,{space})}>{space==='original'?t('恢复导入颜色','Restore imported color'):t('指定输入配置','Assign input profile')}</button>
   </>}
 </details>
}

export function ColorPanel({doc,act,proof,setProof,canvas,setCanvas,save,drafting,openRaw}:Props){
 const [expanded,expand]=useState(false)
 const s=doc.state,info=doc.color
 const views:[Proof['source'],string][]=[['current',t('正常','Normal')],['proof',t('校样','Proof')],['clipping',t('裁切','Clip')],['gamut',t('色域','Gamut')]]
 const hint=limits(info)
 return <div className="cmPanel">
   <div className="cmBar">
    <strong>RawTherapee {s.rt.version}</strong>
    <button type="button" aria-expanded={expanded} onClick={()=>{
      if(expanded)setProof({...proof,source:'current',picking:false,spot:undefined})
      expand(!expanded)
    }}><ChartNoAxesCombined/>{t('色彩校样','Soft proof')}<ChevronDown/></button>
   </div>
   {doc.meta.raw&&<button type="button" className="cmRawLink" onClick={openRaw}>
     <span>Float32 · Rec.2020</span>
     <span>{t('前往暗房','Darkroom')} ›</span>
   </button>}
   {expanded&&<div className="cmInspect">
     <dl>
      <dt>{t('输入','Input')}</dt><dd>{info?.inputModel==='CMYK'?'CMYK · ':info?.inputModel==='GRAY'?t('灰度 · ','Gray · '):''}{info?.input||'sRGB'} {info?.bits?info.bits+' bit':''}
        {info?.assigned?t('（已指定）',' (assigned)'):!doc.meta.raw&&info?.tagged===false&&t('（未标记）',' (untagged)')}</dd>
      <dt>{t('工作空间','Working')}</dt><dd>Linear Rec.2020</dd>
     </dl>
     {!doc.meta.raw&&(!info?.inputModel||info.inputModel==='RGB')&&!s.rt.wide&&!s.rt.pending&&<InputProfile key={info?.assigned||'original'} doc={doc} act={act}/>}
     <label className="cmDisplay"><span>{t('画布显示','Canvas')}</span>
       <select aria-label={t('画布显示','Canvas space')} value={canvas} onChange={e=>setCanvas(e.target.value as CanvasSpace)}>
         <option value="srgb">sRGB</option><option value="display-p3">Display P3</option>
       </select>
     </label>
     {canvas==='display-p3'&&!window.matchMedia('(color-gamut: p3)').matches&&<small className="cmWarning">{t('浏览器未报告 P3 显示能力，屏幕可见颜色可能受限。','The browser does not report P3 support. Visible colors may be limited.')}</small>}
     {s.custom?.colorSpace==='linear-rec2020'&&<small>{t('当前算法使用线性 Float32。','The linear float algorithm uses Float32.')}</small>}
     {hint&&<small className="cmWarning">{hint}</small>}
     {info?.managedLayers&&<small>{t('图层按目标 RGB 空间合成。印刷输出在线性 RGB 合成后分色。','Layers blend in the destination RGB space. Print uses a linear RGB composite before separation.')}</small>}
     <ColorSpace allowPrint value={proof} change={v=>setProof({...proof,...v,paper:v.space?false:proof.paper})}/>
     <div className="cmModes">{views.map(([k,n])=>
      <button key={k} type="button" aria-pressed={k===proof.source||k==='clipping'&&proof.source==='clipping8'} onClick={()=>setProof({...proof,source:k})}>{n}</button>)}</div>
     {proof.source==='proof'&&proof.model==='CMYK'&&<label className="cmCheck">
       <input type="checkbox" checked={!!proof.paper} onChange={e=>setProof({...proof,paper:e.target.checked})}/>
       {t('模拟纸白和墨黑','Simulate paper and ink')}
     </label>}
     {proof.source.startsWith('clipping')&&<label className="cmCheck">
       <input type="checkbox" checked={proof.source==='clipping8'} onChange={e=>setProof({...proof,source:e.target.checked?'clipping8':'clipping'})}/>
       {t('模拟 8 位量化（压缩前）','8-bit before compression')}
     </label>}
     {proof.source==='clipping8'&&proof.model!=='CMYK'&&<label className="cmCheck">
       <input type="checkbox" checked={!!proof.dither} onChange={e=>setProof({...proof,dither:e.target.checked})}/>
       {t('抖动减轻色带','Dither gradients')}
     </label>}
     <small>{proof.source==='gamut'?t('洋红标出转换前超出目标色域的像素。','Magenta marks out-of-gamut pixels before conversion.'):
       proof.source.startsWith('clipping')?t('橙色为高光，浅蓝为暗部。红色和深蓝代表三通道同时裁切。','Orange and light blue mark individual channels. Red and dark blue mark pure white and black.'):
       proof.source==='proof'?t('模拟目标空间并转回画布色域，仅影响预览。','Simulated in the target profile for preview only.'):
       t('选择校样、裁切或色域，在画布上检查。','Check proof, clipping or gamut on the canvas.')}</small>
     <Sampler {...{doc,proof,setProof,drafting,save}}/>
     <Diagnostics {...{doc,proof,drafting}}/>
   </div>}
 </div>
}

type RawLevels={
 channels:{channel:string,samples:number,clipped:number}[],
 bayerCells?:{total:number,partial:number,full:number}|null
}

export function SensorHighlights({id}:{id:string}){
 const [report,show]=useState<RawLevels>()
 const [busy,setBusy]=useState(false)
 const [error,warn]=useState('')
 function percent(n:number,total:number){
   if(!n)return '0%'
   return n/total<.0001?'<0.01%':(100*n/total).toFixed(2)+'%'
 }
 async function analyze(){
   if(busy)return
   setBusy(true);warn('')
   try{show(await api('raw/'+id+'?mode=clipping'))}
   catch(e){warn((e as Error).message)}
   finally{setBusy(false)}
 }
 const cells=report?.bayerCells
 const counts=new Map<string,[number,number]>()
 for(const site of report?.channels||[]){
   const [n,total]=counts.get(site.channel)||[0,0]
   counts.set(site.channel,[n+site.clipped,total+site.samples])
 }
 return <div className="cmSensor" aria-live="polite">
   {!report&&<button type="button" className="block" onClick={analyze} disabled={busy}>
    {busy?<LoaderCircle className="spin"/>:<ScanLine/>}
    {busy?t('正在读取原片…','Reading RAW…'):t('检查 RAW 高光','Check RAW highlights')}
   </button>}
   {error&&<p role="alert">{error}</p>}
   {report&&<>
     <h3>{t('RAW 高光','RAW highlights')}</h3>
     <div className="cmSpread">{Array.from(counts,([name,[n,total]])=>
       <span key={name} title={n.toLocaleString()+' / '+total.toLocaleString()}>{name} {percent(n,total)}</span>)}</div>
     {cells?<div>
       <div className="cmSpread"><span>{t('部分饱和','Partly saturated')}</span><strong>{percent(cells.partial,cells.total)}</strong></div>
       <div className="cmSpread"><span>{t('全部饱和','Fully saturated')}</span><strong>{percent(cells.full,cells.total)}</strong></div>
       <small>{t('按原片中每组 2 × 2 感光点统计。部分饱和时，其他感光点可能留有细节。整组饱和的区域只能估算。','Measured in 2 × 2 sensor cells. Partial clipping can leave useful samples. A fully clipped cell requires an estimate.')}</small>
     </div>:<small>{t('此阵列仅列出各通道达到白电平的比例。','This sensor supports saturation by channel only.')}</small>}
   </>}
 </div>
}
