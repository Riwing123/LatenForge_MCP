import React,{useRef,useState} from 'react'
import {ChevronDown,Download,Upload} from 'lucide-react'
import {Doc} from './api'
import {Sl} from './Slider'
import {ToneCurve} from './ToneCurve'
import {text as t} from './ColorSpace'
import spec from '../app/rt_controls.json'

type Field=keyof typeof spec
type Values=Record<string,any>
type Props={doc:Doc,save:(v:Values,title:string)=>void,draft:(v:Values,title:string)=>void,
  flush:(title:string)=>void,cancel:()=>void,values:Values}
const profiles=[
 ['standard','标准胶片曲线','Standard film curve'],['medium','标准 · 中感光度','Standard · medium ISO'],
 ['high','标准 · 高感光度','Standard · high ISO'],['auto','匹配机内影调','Auto-matched curve'],
 ['neutral','中性','Neutral'],['unclipped','保留动态范围','Unclipped']
]
const curves=[['curve','RGB','#eee'],['redCurve','R','#ef705a'],['greenCurve','G','#7ac890'],['blueCurve','B','#6aa7ff']]
export function Professional({doc,values:v,save,draft,flush,cancel}:Props){
 const raw=doc.meta.raw
 const [channel,setChannel]=useState(0)
 function slider(key:Field){
   const [,,min,max,step,reset,zh,en,unit]=spec[key] as [string,string,number,number,number,number,string,string,string]
   const label=t(zh,en)
   return <Sl key={key} numeric {...{label,min,max,step,reset,unit}} value={v[key]}
      change={n=>draft({[key]:n},label)} finish={()=>flush(label)}/>
 }
 function toggle(key:string,zh:string,en:string){
   const label=t(zh,en)
   return <label className="rtToggle"><input type="checkbox" checked={!!v[key]}
       onChange={e=>save({[key]:e.target.checked},label)}/>{label}</label>
 }
 function pick(key:string,zh:string,en:string,options:string[][]){
   const label=t(zh,en)
   return <label className="rtChoice"><span>{label}</span><select aria-label={label} value={v[key]}
     onChange={e=>save({[key]:e.target.value},label)}>
     {!options.some(o=>o[0]===v[key])&&<option value={v[key]}>{v[key]}</option>}
     {options.map(([value,z,e])=><option key={value} value={value}>{z?t(z,e):value}</option>)}
   </select></label>
 }
 function section(id:string,zh:string,en:string,children:React.ReactNode,open=false){
   return <details className="cmGroup" data-group={id} open={open}>
     <summary><ChevronDown/>{t(zh,en)}</summary>{children}</details>
 }
 const [curveKey,,color]=curves[channel]
 const data:number[]=v[curveKey]||[0]
 const points:[number,number][]=[]
 if(data[0]===1)for(let i=1;i+1<data.length;i+=2)points.push([data[i],data[i+1]])
 const updateCurve=(p:number[][])=>({[curveKey]:p.length?[1,...p.flat()]:[0]})
 const title=t('调整曲线','Tone curve')
 const bands=[['红','Red'],['黄','Yellow'],['绿','Green'],['青','Cyan'],['蓝','Blue'],['洋红','Magenta']]
 const [band,setBand]=useState(0)
 function hsv(key:string,zh:string,en:string){
   const label=t(zh,en)
   const a:number[]=v[key]
   const ok=a[0]===1&&a.length===25&&bands.every((_,i)=>Math.abs(a[4*i+1]-i/6)<.00001)
   if(a[0]!==0&&!ok)return <button className="block" onClick={()=>save({[key]:[0]},label)}>{t('重置自定义曲线','Reset custom curve')} · {label}</button>
   const curve=ok?a:[1,...bands.flatMap((_,i)=>[i/6,.5,.35,.35])]
   const j=4*band+2
   return <Sl numeric label={label} value={Math.round((curve[j]-.5)*200)} change={n=>{
     const copy=[...curve];copy[j]=.5+n/200;draft({[key]:copy},label)
   }} finish={()=>flush(label)}/>
 }
 return <div className="cmTools rtControls">
   {section('light','光线','Light',<>
     {toggle('autoExposure','自动曝光','Auto exposure')}
     {slider('exposure')}{slider('contrast')}{slider('brightness')}{slider('black')}
     {raw&&<>{toggle('reconstruct','高光重建','Highlight reconstruction')}
       {pick('reconstruction','重建方式','Recovery',[['Coloropp','对色','Color opposed'],['Color','颜色传播','Color propagation'],['Blend','混合','Blend'],['Luminance','亮度','Luminance'],['CIELab']])}</>}
     {slider('highlightCompression')}{slider('highlightThreshold')}
     {toggle('shadowEnabled','阴影与高光','Shadows & highlights')}
     {slider('highlights')}{slider('shadows')}{slider('radius')}
   </>,true)}
   {section('color','白平衡与色彩','White balance & color',<>
     {pick('whiteBalance','白平衡','Balance',[['Camera','拍摄时','Camera'],['Custom','自定义','Custom'],['autitcgreen','自动 · 色温相关','Auto · ITC'],['autold','自动 · RGB','Auto · RGB'],['off','关闭','Off']])}
     {v.whiteBalance!=='Custom'&&<small>{t('调整色温或增益即切换至自定义。','Moving either slider switches to Custom.')}</small>}
     {slider('temperature')}{slider('green')}{slider('saturation')}
     {toggle('vibranceEnabled','自然饱和度','Vibrance')}{slider('vibrance')}{slider('saturated')}
     {toggle('protectSkin','保护肤色','Protect skin tones')}{toggle('monochrome','黑白','Black & white')}
   </>,true)}
   <ToneCurve key={curveKey} curve={points} color={color} modified={data[0]!==0}
      tabs={<div className="options">{curves.map(([k,name],i)=><button key={k} type="button" className={i===channel?'selected':''} onClick={()=>setChannel(i)}>{name}</button>)}</div>}
      change={points=>draft(updateCurve(points),title)} save={points=>save(updateCurve(points),title)}
      finish={()=>flush(title)} cancel={cancel}>
      {channel===0&&pick('curveMode','模式','Mode',[['Standard','标准','Standard'],['FilmLike','胶片','Film-like'],['Luminance','亮度','Luminance'],['Perceptual','感知','Perceptual']])}
      {data[0]!==0&&data[0]!==1&&<small>{t('编辑会替换导入的特殊曲线。','Editing replaces the imported curve type.')}</small>}
   </ToneCurve>
   {section('hsv','HSV 混色器','HSV equalizer',<>
     {toggle('hsvEnabled','启用混色','Enable HSV')}
     <div className="options grid3">{bands.map(([z,e],i)=><button key={e} className={band===i?'selected':''} onClick={()=>setBand(i)}>{t(z,e)}</button>)}</div>
     {hsv('hueCurve','色相','Hue')}{hsv('satCurve','饱和度','Saturation')}{hsv('valueCurve','明度','Value')}
   </>)}
   {section('detail','细节与降噪','Detail & noise',<>
     <small>{t('在 100% 下检查正式显影结果。','Inspect the finished render at 100%.')}</small>
     {raw&&toggle('captureSharpen','捕获锐化','Capture sharpening')}
     {toggle('sharpen','锐化','Sharpen')}{slider('sharpenAmount')}{slider('sharpenRadius')}
     {toggle('denoise','降噪','Noise reduction')}{slider('lumaNoise')}{slider('chromaNoise')}
     {toggle('dehaze','去雾','Dehaze')}{slider('dehazeAmount')}
     {toggle('defringe','去紫边','Defringe')}{slider('defringeRadius')}
   </>)}
   {section('lens','光学与传感器','Lens & sensor',<>
     {pick('lensMode','Lensfun','Lensfun',[['none','关闭','Off'],['lfauto','自动匹配','Automatic']])}
     {toggle('distortion','畸变校正','Distortion')}{toggle('vignetting','暗角校正','Vignetting')}{toggle('lensCA','镜头色差','Chromatic aberration')}
     {raw&&<>{toggle('rawCA','RAW 色差','RAW CA')}
       {pick('demosaic','拜耳去马赛克','Bayer demosaic',['amaze','rcd','dcb','lmmse','igv','vng4','fast'].map(n=>[n]))}</>}
     <small>{t('几何校正会移动画面内容，修改后请复查选区。','Recheck masks after changing lens geometry.')}</small>
   </>)}
 </div>
}

export function Recipes({doc,save,output,report}:{doc:Doc,save:Props['save'],output:()=>void,report:(s:string)=>void}){
 const file=useRef<HTMLInputElement>(null)
 const rt=doc.state.rt
 return <div className="rtControls">
  <div className="line"><strong>RawTherapee {rt.version}</strong><span>{rt.pending?t('后台显影中','Rendering in background'):rt.wide?'Float32 · Rec.2020':'RGB'}</span></div>
  <h3>{t('切换显影起点','Processing profile')}</h3>
  <div className="options grid2">{profiles.filter(([id])=>doc.meta.raw||!['unclipped','auto'].includes(id)).map(([id,z,e])=>
    <button key={id} className={rt.profile===id?'selected':''} onClick={()=>save({profile:id},t(z,e))}>{t(z,e)}</button>)}</div>
  <p className="help">{t('选择起点会重置全局显影，保留智能算法、图层和选区。可撤销。','Profiles replace development settings. Algorithms, layers and masks stay editable.')}</p>
  <h3>{t('显影配方','Processing profile')} · PP3</h3>
  <input type="file" hidden accept=".pp3" ref={file} onChange={async e=>{
    const f=e.target.files?.[0];e.target.value=''
    if(!f)return
    try{
      if(f.size>1048576)throw Error(t('配方不能超过 1 MiB','Profile exceeds 1 MiB'))
      save({pp3:await f.text()},t('导入 PP3','Import PP3'))
    }catch(err:any){report(err.message)}
  }}/>
  <div className="options grid2">
   <button onClick={()=>file.current?.click()}><Upload/>{t('导入配方','Import')}</button>
   <button onClick={output}><Download/>{t('导出配方','Export')}</button>
  </div>
  <p className="help">{t('PP3 仅包含全局显影设置。','PP3 includes only development settings.')}</p>
 </div>
}
