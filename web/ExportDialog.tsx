import React,{useEffect,useRef,useState} from 'react'
import {Download,Link2,Link2Off,RotateCcw,X,ZoomIn,ZoomOut,Expand,Folder,LoaderCircle} from 'lucide-react'
import {api,Doc,hasMask,request} from './api'
import {lang,tr} from './i18n'
import './export.css'
import {ColorSpace,limits,Proof as ProofTarget,Transform} from './ColorSpace'

const t=(zh:string,en:string)=>lang==='zh'?zh:en
const formats={jpg:'JPEG',png:'PNG',tif:'TIFF',psd:'PSD',webp:'WebP'} as const
type Format=keyof typeof formats
type Mode='png'|'cutout'|'alpha'
type Settings=Transform&{
 scene:boolean,dither:boolean,
 format:Format,mode:Mode,width:number,height:number,locked:boolean,depth:8|16|32,quality:number,ppi:number,
 resample:string,embedProfile:boolean,progressive:boolean,subsample:boolean,lossless:boolean,
 pngCompression:number,zip:boolean,layers:boolean,includeOriginal:boolean
}
type Props={doc:Doc,proofTarget:ProofTarget,close:()=>void,done:(result:any)=>void,setJob:(title:string)=>void}
type Proof={key:string,url:string,estimate:number}
const sizes=(b:number)=>{
 const n=Math.min(3,Math.max(0,Math.floor(Math.log2(b||1)/10)))
 return (b/(1024**n)).toFixed(n===0?0:1)+' '+['B','KiB','MiB','GiB'][n]
}
function defaults(doc:Doc):Settings{
 return {format:'jpg',mode:'png',width:doc.meta.w,height:doc.meta.h,locked:true,depth:16,quality:94,
  ppi:300,resample:'auto',embedProfile:true,progressive:false,subsample:false,lossless:false,pngCompression:6,
  zip:false,layers:true,includeOriginal:false,scene:false,dither:false,space:'srgb',intent:'perceptual',bpc:true}
}

function NumberField({label,value,change,max,min=1,unit}:{label:string,value:number,change:(n:number)=>void,max:number,min?:number,unit?:string}){
 return <div className="exNumber"><input type="number" required step="1" min={min} max={max} aria-label={label}
   value={value||min===0?value:''} onChange={e=>change(Number(e.target.value))}/>{unit&&<span>{unit}</span>}</div>
}

function ScaleControl({label,value,change,min=1,max=100}:{label:string,value:number,change:(n:number)=>void,min?:number,max?:number}){
 return <div className="exRow exRange"><span>{label}</span>
   <input type="range" aria-label={label} value={value} min={min} max={max} step={1} onChange={e=>change(Number(e.target.value))}/>
   <NumberField label={label} value={value} change={change} min={min} max={max}/>
 </div>
}

function Toggle({label,on,change}:{label:string,on:boolean,change:(v:boolean)=>void}){
 return <label className="exToggle"><input type="checkbox" checked={on} onChange={e=>change(e.target.checked)}/>{label}</label>
}

function Preview({proof,loading,transparent,summary}:{proof?:Proof,loading:boolean,transparent:boolean,summary:string}){
 const [zoom,set]=useState(1)
 const area=useRef<HTMLDivElement>(null)
 const drag=useRef<{x:number,y:number,left:number,top:number}|null>(null)
 function resize(next:number){
   const el=area.current
   if(!el)return
   const x=(el.scrollLeft+el.clientWidth/2)/zoom,y=(el.scrollTop+el.clientHeight/2)/zoom
   set(next)
   requestAnimationFrame(()=>{el.scrollLeft=x*next-el.clientWidth/2;el.scrollTop=y*next-el.clientHeight/2})
 }
 return <div className="exPreview">
   <div ref={area} className="exPhoto" data-zoom={zoom>1} data-transparent={transparent}
     onPointerDown={e=>{
       if(zoom===1)return
       const el=e.currentTarget
       el.setPointerCapture(e.pointerId)
       drag.current={x:e.clientX,y:e.clientY,left:el.scrollLeft,top:el.scrollTop}
     }}
     onPointerMove={e=>{
       const d=drag.current
       if(d){e.currentTarget.scrollLeft=d.left+d.x-e.clientX;e.currentTarget.scrollTop=d.top+d.y-e.clientY}
     }}
     onLostPointerCapture={()=>{drag.current=null}}
     onDoubleClick={()=>resize(zoom===1?2:1)}>
     {proof&&<img src={proof.url} draggable={false} alt={t('导出预览','Export preview')}
       style={{width:(zoom*100)+'%',height:(zoom*100)+'%'}}/>}
   </div>
   {loading&&<span className="exLoading" role="status"><LoaderCircle className="spin"/>{t('正在预览','Rendering preview')}</span>}
   <div className="exToolbar">
     <div><button type="button" title={tr('缩小')} disabled={zoom===1} onClick={()=>resize(zoom-.5)}><ZoomOut/></button>
       <button type="button" title={tr('适应画布')} onClick={()=>resize(1)}>{zoom===1?<Expand/>:zoom+'×'}</button>
       <button type="button" title={tr('放大')} disabled={zoom>=4} onClick={()=>resize(zoom+.5)}><ZoomIn/></button></div>
     <span aria-live="polite">{summary}</span>
   </div>
 </div>
}

export function ExportDialog({doc,proofTarget,close,done,setJob}:Props){
 const modal=useRef<HTMLDialogElement>(null)
 const {meta,state}=doc
 const initialName=()=>Array.from(meta.name.replace(/\.[^.]+$/,'')).slice(0,54).join('')+'-v'+doc.rev
 const [name,setName]=useState(initialName),[s,set]=useState(()=>defaults(doc))
 const [preset,setPreset]=useState('high'),[copy,download]=useState(false)
 const [busy,working]=useState(false),[problem,error]=useState(''),[proof,show]=useState<Proof>()
 const [fault,fail]=useState(''),[retry,again]=useState(0)
 const f=s.format,format=f==='png'?s.mode:f
 const mask=hasMask(state.mask),bitmap=f==='jpg'||f==='webp'
 const bit=bitmap?8:s.depth
 const label=tr('导出')
 const stem=name.toLowerCase().endsWith('.'+f)?name.slice(0,-f.length-1):name
 const warning=!stem.trim()||stem!==stem.trim()||/[<>:"/\\|?*\x00-\x1f]|\.$/.test(stem)||/^(con|prn|nul|aux|com[1-9¹²³]|lpt[1-9¹²³]) *(\.|$)/i.test(stem)||new TextEncoder().encode(stem).length>230?
   t('请输入有效的文件名，不含路径或结尾空格','Enter a valid filename without paths or trailing spaces.'):
   format==='cutout'&&!mask?tr('请先建立选区'):''
 const max=f==='webp'?16383:30000
 const dimensions=[s.width,s.height].every(n=>Number.isInteger(n)&&n>0&&n<=max)&&s.width*s.height<=100000000
 const issue=!dimensions?t('尺寸需为正整数，单边最多 ','Whole pixels only. Max side ')+max+t(' px，总计不超过 1 亿像素。',' px and 100 MP total.'):
   f!=='webp'&&(!Number.isInteger(s.ppi)||s.ppi<1||s.ppi>2400)?t('分辨率范围为 1–2400 ppi','Use 1–2400 ppi'):
   bitmap&&!(f==='webp'&&s.lossless)&&(!Number.isInteger(s.quality)||s.quality<1||s.quality>100)?t('品质范围为 1–100','Use quality 1–100'):
   f==='png'&&(!Number.isInteger(s.pngCompression)||s.pngCompression<0||s.pngCompression>9)?t('压缩级别为 0–9','Compression must be 0–9'):''
 const options={width:s.width,height:s.height,ppi:f==='webp'?undefined:s.ppi,resample:s.resample,depth:bit,
   ...(bit===8&&format!=='alpha'&&s.model!=='CMYK'?{dither:s.dither}:{}),
   embedProfile:format!=='alpha'&&(s.embedProfile||s.space!=='srgb'),
   ...(format!=='alpha'?{space:s.space,intent:s.intent,bpc:s.bpc&&s.intent!=='absolute',scene:s.scene}:{}),
   ...(f==='psd'?{layers:s.layers,includeOriginal:s.layers&&s.includeOriginal}:{}),
   ...(bitmap&&!(f==='webp'&&s.lossless)?{quality:s.quality}:{}),...(f==='jpg'?{progressive:s.progressive,subsample:s.subsample}:{}),
   ...(f==='webp'?{lossless:s.lossless}:{}),...(f==='png'?{pngCompression:s.pngCompression}:{}),...(f==='tif'?{zip:s.zip}:{})}
 const key=issue||(format==='cutout'&&!mask)?'':JSON.stringify({head:doc.head,format,options})
 const current=!!key&&proof?.key===key
 const layers=1+state.layers.length+Number(!!state.protection)+Number(s.includeOriginal)
 useEffect(()=>{
   const d=modal.current!;d.showModal()
   return()=>d.close()
 },[])
 useEffect(()=>{
   fail('')
   if(!key)return
   const ctl=new AbortController()
   const timer=setTimeout(async()=>{
     try{
       const r=await request('export-preview/'+meta.id,JSON.parse(key),ctl.signal)
       const data=await r.blob()
       if(!ctl.signal.aborted)show({key,url:URL.createObjectURL(data),estimate:Number(r.headers.get('X-Estimated-Bytes'))})
     }catch(e:any){if(!ctl.signal.aborted)fail(e.message)}
   },180)
   return()=>{clearTimeout(timer);ctl.abort()}
 },[key,meta.id,retry])
 useEffect(()=>()=>{if(proof)URL.revokeObjectURL(proof.url)},[proof])
 function update(change:Partial<Settings>){
   set(s=>{
     const next={...s,...change}
     if(next.format!=='tif'&&next.depth===32)next.depth=16
     if(next.model==='CMYK'&&(next.format!=='tif'||next.depth===32)){next.model='RGB';next.space='srgb'}
     if(next.depth!==32)next.scene=false
     else next.space='linear-rec2020'
     if(next.space==='linear-rec2020'&&(next.depth===8||next.format==='jpg'||next.format==='webp'))next.space='srgb'
     if(next.space!=='srgb')next.embedProfile=true
     return next
   });setPreset('custom');error('')
 }
 function choose(value:string){
   const base=defaults(doc)
   const ratio=Math.min(1,2048/Math.max(meta.w,meta.h))
   const presets:Record<string,Partial<Settings>>={
     high:{},share:{quality:86,progressive:true,ppi:72,width:Math.max(1,Math.round(meta.w*ratio)),height:Math.max(1,Math.round(meta.h*ratio))},
     print:{format:'tif',depth:16,zip:true},layers:{format:'psd',depth:16},
     wide:{format:'tif',space:'prophoto-rgb',depth:16,zip:true},
     linear:{format:'tif',space:'linear-rec2020',depth:32,scene:true},
     cutout:{format:'png',mode:'cutout'},alpha:{format:'png',mode:'alpha'}
   }
   set({...base,...presets[value]});setPreset(value);error('')
 }
 function dimension(axis:'width'|'height',n:number){
   if(!s.locked||n<1){update({[axis]:n});return}
   if(axis==='width')update({width:n,height:Math.max(1,Math.round(n*meta.h/meta.w))})
   else update({height:n,width:Math.max(1,Math.round(n*meta.w/meta.h))})
 }
 function scale(percent:number){
   update({width:Math.max(1,Math.round(meta.w*percent/100)),height:Math.max(1,Math.round(meta.h*percent/100)),locked:true})
 }
 const saving=useRef(false)
 async function save(e:React.FormEvent){
   e.preventDefault()
   if(saving.current||warning||issue||!current||fault)return
   saving.current=true;working(true);setJob('正在导出');error('')
   try{
     const result=await api('export/'+meta.id,{head:doc.head,format,options:{...options,name:stem}})
     if(copy){
       const a=document.createElement('a')
       a.href='/api/files/'+encodeURIComponent(result.name);a.download=result.name
       a.click()
     }
     done(result)
   }catch(e:any){error(e.message)}
   finally{saving.current=false;working(false);setJob('')}
 }
 const msg=warning||issue||problem||fault
 const summary=[dimensions?s.width+' × '+s.height+' px':'—',bit+' bit',
    current?t('约 ','~')+sizes(proof.estimate):'—'].join('  ·  ')
 const row=(label:string,content:React.ReactNode)=><label className="exRow"><span>{label}</span>{content}</label>

 return <dialog className="exportBox" aria-labelledby="exportTitle" ref={modal}
   onCancel={e=>{e.preventDefault();if(!busy)close()}}>
   <form onSubmit={save}>
    <div className="exTop">
     <h1 id="exportTitle">{t('导出为','Export as')}</h1>
     <span title={meta.name}>{meta.name} · V{doc.rev}</span>
     <button type="button" disabled={busy} onClick={()=>{setName(initialName());choose('high');download(false)}} title={t('恢复默认设置','Reset to defaults')}><RotateCcw/></button>
     <button type="button" disabled={busy} onClick={close} title={t('关闭导出','Close export')}><X/></button>
    </div>
    <div className="exBody">
     <Preview proof={proof} loading={!!key&&!current&&!fault} transparent={format==='cutout'} summary={summary}/>
     <fieldset disabled={busy} className="exFields">
      <div className="exGroup">
       {row(t('预设','Preset'),<select aria-label={t('预设','Preset')} value={preset} onChange={e=>choose(e.target.value)}>
         <option value="custom" disabled>{t('自定义','Custom')}</option>
         <option value="high">{t('高品质 JPEG · 原尺寸','High-quality JPEG · full size')}</option>
         <option value="share">{t('网络分享 · 长边 ≤ 2048 px','Share · up to 2048 px')}</option>
         <option value="print">{t('打印 TIFF · 16 位','Print TIFF · 16 bit')}</option>
         <option value="wide">{t('后期 TIFF · ProPhoto RGB 16 位','Editing TIFF · ProPhoto RGB 16 bit')}</option>
         {doc.color?.scene&&<option value="linear">{t('RT 显影底图 TIFF · 32 位','RT master TIFF · 32 bit')}</option>}
         <option value="layers">{t('Photoshop · 分层 PSD','Photoshop · layered PSD')}</option>
         <option value="cutout" disabled={!mask}>{t('透明抠图 · PNG','Transparent PNG')}</option>
         <option value="alpha" disabled={!mask}>{t('蒙版 · 灰度 PNG','Mask · grayscale PNG')}</option>
       </select>)}
       {row(t('文件名','File name'),<div className="exName"><input type="text" value={name} maxLength={120}
         aria-label={t('文件名','File name')} onBlur={()=>{if(!warning)setName(stem)}} onChange={e=>{setName(e.target.value);error('')}}/>
         <span>.{f}</span></div>)}
      </div>
      <div className="exGroup">
       <h3>{t('文件设置','File settings')}</h3>
       <div role="group" aria-label={t('文件格式','File format')} className="exFormats">
        {(Object.keys(formats) as Format[]).map(k=><button type="button" key={k} aria-pressed={k===f}
          onClick={()=>{if(k!==f)update({format:k,mode:'png',includeOriginal:false})}}>{formats[k]}</button>)}
       </div>
       {f==='png'&&row(t('内容','Content'),<select aria-label={t('内容','Content')} value={s.mode} onChange={e=>update({mode:e.target.value as Mode})}>
         <option value="png">{t('完整图像','Image')}</option>
         <option disabled={!mask} value="cutout">{t('透明抠图 · 当前选区','Cutout · selection')}</option>
         <option disabled={!mask} value="alpha">{t('蒙版 · 灰度','Mask · grayscale')}</option>
       </select>)}
       {!bitmap&&row(t('位深','Bit depth'),<select aria-label={t('位深','Bit depth')} value={s.depth} onChange={e=>update({depth:Number(e.target.value) as 8|16|32})}>
          <option value="8">{t('8 位 / 通道','8 bits / channel')}</option><option value="16">{t('16 位 / 通道','16 bits / channel')}</option>
          {f==='tif'&&<option value="32">{t('32 位浮点 / 通道','32-bit float / channel')}</option>}
       </select>)}
       {bit===32&&<>
          {doc.color?.scene&&<Toggle label={t('仅输出 RT 显影底图','Export RT master only')} on={s.scene} change={scene=>update({scene})}/>}
          <p>{s.scene?t('输出当前 RT 配方的线性结果，跳过后续算法、局部调整、修形与图层。','Exports the current RT result before custom algorithms, local edits, reshaping and layers.'):
           t('导出当前成片的线性 Rec.2020 数值，包含已应用的影调。','Exports the current edit in linear Rec.2020 with tone adjustments applied.')}</p>
        </>}
       {f==='webp'&&<Toggle label={t('无损压缩','Lossless')} on={s.lossless} change={lossless=>update({lossless})}/>}
       {bitmap&&!(f==='webp'&&s.lossless)&&<ScaleControl label={t('品质','Quality')} value={s.quality} change={quality=>update({quality})}/>}
       {f==='jpg'&&<div className="exChecks">
         <Toggle label={t('渐进式','Progressive')} on={s.progressive} change={progressive=>update({progressive})}/>
         <Toggle label={t('色度采样 4:2:0','Subsample 4:2:0')} on={s.subsample} change={subsample=>update({subsample})}/>
       </div>}
       {f==='png'&&<ScaleControl label={t('无损压缩','Deflate')} min={0} max={9} value={s.pngCompression} change={pngCompression=>update({pngCompression})}/>}
       {f==='tif'&&<Toggle label={t('ZIP 无损压缩','ZIP compression')} on={s.zip} change={zip=>update({zip})}/>}
       {f==='psd'&&<>
         <Toggle label={t('保留图层','Preserve layers')+(s.layers?'  ·  '+layers+t(' 层',' layers'):'')} on={s.layers} change={layers=>update({layers,includeOriginal:false})}/>
         {s.layers&&<Toggle label={t('附带隐藏的原始底图','Include hidden original image')} on={s.includeOriginal} change={includeOriginal=>update({includeOriginal})}/>}
         <p>{s.layers?t('调色与修形写入底图，图层和蒙版可在 Photoshop 中继续编辑。','Color and reshaping are rendered into the base. Layers and masks remain editable.'):
           t('将所有可见内容合并为一张图像。','Merge visible content into one image.')}</p>
       </>}
      </div>
      <div className="exGroup">
       <div className="exSection"><h3>{tr('图像尺寸')}</h3>
         <div>{[25,50,100].map(n=><button type="button" key={n} onClick={()=>scale(n)} aria-pressed={Math.max(1,Math.round(meta.w*n/100))===s.width&&Math.max(1,Math.round(meta.h*n/100))===s.height}>{n===100?t('原尺寸','Original'):n+'%'}</button>)}</div>
       </div>
       <div className="exSize">
         <label>{t('宽度','Width')}<NumberField label={t('宽度','Width')} unit="px" value={s.width} max={max} change={n=>dimension('width',n)}/></label>
         <button type="button" aria-pressed={s.locked} title={t('锁定宽高比','Lock aspect ratio')} onClick={()=>update(s.locked?{locked:false}:{locked:true,height:Math.max(1,Math.round(s.width*meta.h/meta.w))})}>{s.locked?<Link2/>:<Link2Off/>}</button>
         <label>{t('高度','Height')}<NumberField label={t('高度','Height')} unit="px" value={s.height} max={max} change={n=>dimension('height',n)}/></label>
       </div>
       {row(t('重新采样','Resample'),<select aria-label={t('重新采样','Resample')} value={s.resample} onChange={e=>update({resample:e.target.value})}>
         <option value="auto">{t('自动','Automatic')}</option><option value="bicubic">{t('双三次','Bicubic')}</option>
         <option value="lanczos">{t('Lanczos · 保留细节','Lanczos · detail')}</option>
         <option value="bilinear">{t('双线性','Bilinear')}</option><option value="nearest">{t('邻近','Nearest neighbor')}</option>
       </select>)}
       {f!=='webp'&&<div className="exRow"><span>{t('分辨率','Resolution')}</span><div className="exDensity">
        <NumberField label={t('分辨率','Resolution')} value={s.ppi} max={2400} change={ppi=>update({ppi})} unit="ppi"/>
        {dimensions&&s.ppi>0&&<small>{(s.width*2.54/s.ppi).toFixed(1)} × {(s.height*2.54/s.ppi).toFixed(1)} cm</small>}</div></div>}
      </div>
      {format!=='alpha'&&<div className="exGroup">
       <div className="exSection">
        <h3>{t('颜色空间','Color space')}</h3>
        {bit!==32&&!(proofTarget.space==='linear-rec2020'&&bit===8)&&
          (s.space!==proofTarget.space||s.intent!==proofTarget.intent||s.bpc!==proofTarget.bpc||bit===8&&proofTarget.model!=='CMYK'&&s.dither!==!!proofTarget.dither)&&
          <button type="button" onClick={()=>update({space:proofTarget.space,intent:proofTarget.intent,bpc:proofTarget.bpc,model:proofTarget.model,dither:!!proofTarget.dither,
            ...(proofTarget.model==='CMYK'?{format:'tif',depth:16,mode:'png',includeOriginal:false} as const:{})})}>
            {t('沿用校样设置','Match proof')}{proofTarget.model==='CMYK'?' · TIFF':''}</button>}
       </div>
       <ColorSpace allowPrint={f==='tif'&&bit!==32} value={s} change={update} depth={bit}/>
       {bit===8&&s.model!=='CMYK'&&<Toggle label={t('抖动减轻色带','Dither gradients')} on={s.dither} change={dither=>update({dither})}/>}
       {s.model==='CMYK'&&<p>{t('四色分色 TIFF。可在色彩校样中检查各色版和峰值总墨量。','Separated CMYK TIFF. Check ink channels and peak coverage in Soft proof.')}</p>}
       {s.space==='srgb'?<Toggle label={t('嵌入 sRGB 颜色配置文件','Embed sRGB color profile')} on={s.embedProfile} change={embedProfile=>update({embedProfile})}/>:
        <p>{t('将转换像素并嵌入目标 ICC 配置文件。','Pixels are converted and the destination ICC profile is embedded.')}</p>}
       {!s.scene&&s.space!=='srgb'&&limits(doc.color)&&<p className="cmWarning">{limits(doc.color)}</p>}
       {s.space!=='srgb'&&f==='psd'&&s.layers&&state.layers.length>0&&<p>{t('分层文件在其他空间重新混合，边缘和混合模式可能与合成预览略有差别。','Recompositing layers in another color space can change edges and blend modes.')}</p>}
       <p>{t('导出副本不包含相机 EXIF 和定位信息。','Camera EXIF and location are omitted.')}</p>
      </div>}
     </fieldset>
    </div>
    {msg&&<div className="exError" role="alert">{tr(msg)}{fault&&!issue&&!warning&&<button type="button" onClick={()=>again(n=>n+1)}>{t('重试','Retry')}</button>}</div>}
    <div className="exBottom">
     <span title={t('保存至工程的 exports 目录，同名自动编号','Saved in project exports, duplicates are numbered')}><Folder/>{t('工程目录','Project')} / exports</span>
     <div className="exCopy"><Toggle label={t('同时下载副本','Also download a copy')} on={copy} change={v=>{if(!busy)download(v)}}/></div>
     <button type="button" disabled={busy} onClick={close}>{tr('取消')}</button>
     <button type="submit" className="primary" disabled={busy||!current||!!warning||!!issue||!!fault}>
      {busy?<LoaderCircle className="spin"/>:<Download/>}{busy?tr('正在导出'):label+' '+formats[f]}
     </button>
    </div>
   </form>
 </dialog>
}
