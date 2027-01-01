import React,{useEffect,useRef,useState} from 'react'
import {FilePlus2,LoaderCircle} from 'lucide-react'
import {api,ColorStatus} from './api'
import {lang} from './i18n'
import './color.css'

export const text=(zh:string,en:string)=>lang==='zh'?zh:en
export type Transform={space:string,intent:string,bpc:boolean,model?:'RGB'|'CMYK',profileName?:string}
export type CanvasSpace='srgb'|'display-p3'
export type Proof=Transform&{paper?:boolean,dither?:boolean,picking?:boolean,pickFor?:'wb'|'point'|'hsl',band?:{name:string},spot?:[number,number],source:'current'|'proof'|'clipping'|'clipping8'|'gamut'}
export const standard:Proof={space:'srgb',intent:'perceptual',bpc:true,source:'current'}
export const spaceNames:Record<string,string>={
 'srgb':'sRGB','display-p3':'Display P3','adobe-rgb':'Adobe RGB (1998)','prophoto-rgb':'ProPhoto RGB','linear-rec2020':'Linear Rec.2020'
}
type Profile={id:string,name:string,model?:Transform['model'],custom?:boolean}
type Catalog={folder:string,profiles:Profile[],cmm:string}

export function limits(info?:ColorStatus){
 const names:Record<string,string>={custom:text('自定义算法','custom algorithm'),lut:'LUT',layers:text('图层','layers'),protection:text('保护区域','protection')}
 const list=(info?.compatibility||[]).map(k=>names[k]||k)
 return list.length?text('以下步骤使用 sRGB 16 位合成，输出色域受限。','These stages composite in 16-bit sRGB and limit the output gamut. ')+list.join(lang==='zh'?'、':', '):''
}

export function ColorSpace({value,change,depth=16,input=false,allowPrint=false}:{value:Transform,change:(v:Partial<Transform>)=>void,depth?:number,input?:boolean,allowPrint?:boolean}){
 const [catalog,set]=useState<Catalog>()
 const [error,report]=useState('')
 const [loading,busy]=useState(false)
 const file=useRef<HTMLInputElement>(null)
 const refresh=useRef(0)
 useEffect(()=>{
   const ctl=new AbortController(), n=++refresh.current
   api('icc',undefined,false,ctl.signal).then(c=>{if(n===refresh.current)set(c)}).catch(e=>{if(!ctl.signal.aborted)report(e.message)})
   return()=>{ctl.abort();refresh.current++}
 },[])
 async function upload(el:HTMLInputElement){
   const f=el.files?.[0];el.value=''
   if(!f)return
   if(f.size>8*1024*1024){report(text('ICC 文件超过 8 MiB','ICC file exceeds 8 MiB'));return}
   const n=++refresh.current,form=new FormData()
   form.set('file',f);busy(true);report('')
   try{
     const row:Profile=await api('icc',form)
     const c=await api('icc')
     if(n!==refresh.current)return
     set(c)
     if(row.id==='linear-rec2020'&&depth===8){report(text('线性 RGB 需要 16 位或 32 位','Linear RGB requires 16 or 32 bits'));return}
     if(row.model==='CMYK'&&!allowPrint){
       report(text('已导入 CMYK，请在软校样或 8/16 位 TIFF 中选用。','CMYK imported. Select it in Soft proof or in an 8/16-bit TIFF.'));return
     }
     change({space:row.id,model:row.model||'RGB',profileName:row.name})
   }catch(e:any){if(n===refresh.current)report(e.message)}
   finally{if(n===refresh.current)busy(false)}
 }
 const profiles:Profile[]=catalog?.profiles??Object.entries(spaceNames).map(([id,name])=>({id,name}))
 const add=input?text('导入 RGB 配置文件 (.icc / .icm)','Import RGB profile (.icc / .icm)'):text('导入 RGB 或 CMYK 配置文件 (.icc / .icm)','Import RGB or CMYK profile (.icc / .icm)')
 const label=input?text('源配置','Source profile'):text('目标空间','Output profile')
 const selected=profiles.find(p=>p.id===value.space)
 const fixed=depth===32,id=React.useId()
 return <div className="cmTarget">
   <div className="cmPair">
     <label htmlFor={id}>{input?text('源配置','Source'):text('目标空间','Profile')}</label>
     <div className="cmChoose">
       <select id={id} aria-label={label} value={value.space} title={selected?.name} disabled={fixed||loading}
           onChange={e=>{report('');const p=profiles.find(p=>p.id===e.target.value)
             change({space:e.target.value,model:p?.model||'RGB',profileName:p?.name})}}>
         {input&&<option value="original">{text('沿用导入设置','As imported')}</option>}
         {!selected&&value.space!=='original'&&<option value={value.space} disabled>{text('读取配置文件','Loading profile')}</option>}
         {profiles.filter(p=>!input||p.model!=='CMYK').map(p=><option value={p.id} key={p.id}
           disabled={depth===8&&p.id==='linear-rec2020'||p.model==='CMYK'&&!allowPrint}>
           {p.model==='CMYK'?'CMYK · ':''}{p.name}{p.model==='CMYK'&&!allowPrint?' (TIFF)':''}</option>)}
       </select>
       {!fixed&&<button type="button" title={add} aria-label={add} disabled={loading} onClick={()=>file.current?.click()}>
        {loading?<LoaderCircle className="spin"/>:<FilePlus2/>}</button>}
       <input ref={file} hidden type="file" accept=".icc,.icm" onChange={e=>upload(e.currentTarget)}/>
     </div>
   </div>
   {!fixed&&!input&&<>
    <label className="cmPair"><span>{text('转换意图','Intent')}</span>
      <select aria-label={text('转换意图','Rendering intent')} value={value.intent} onChange={e=>change({intent:e.target.value})}>
       <option value="perceptual">{text('感知','Perceptual')}</option>
       <option value="relative">{text('相对比色','Relative colorimetric')}</option>
       <option value="absolute">{text('绝对比色','Absolute colorimetric')}</option>
       <option value="saturation">{text('饱和度','Saturation')}</option>
      </select></label>
    <label className="cmCheck"><input type="checkbox" checked={value.bpc&&value.intent!=='absolute'} disabled={value.intent==='absolute'}
       onChange={e=>change({bpc:e.target.checked})}/>{text('黑点补偿','Black point compensation')}</label>
   </>}
   {!input&&catalog&&<small title={catalog.folder}>{catalog.cmm} · {text('本地 ICC','Local ICC')} {Math.max(0,catalog.profiles.length-5)}</small>}
   {error&&<div role="alert">{error}</div>}
 </div>
}
