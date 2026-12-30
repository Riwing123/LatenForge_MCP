import {useRef,useState} from 'react'
import {Check,Copy,FileUp,FolderInput,FolderOpen,Minus,PenLine,Search,X} from 'lucide-react'
import {api,State} from './api'
import {tr} from './i18n'

type Look=NonNullable<State['look']>
type Entry={asset:string,name:string,filename:string}
type Catalog={folder:string,canOpen:boolean,items:Entry[]}
type Props={
 current:State['look']
 apply:(look:Look,title:string)=>Promise<void>|void
 report:(message:string)=>void
 notify:(message:string)=>void
 busy:(message:string)=>void
}

export function LutLibrary({current,apply,report,notify,busy}:Props){
 const files=useRef<HTMLInputElement>(null),folder=useRef<HTMLInputElement>(null)
 const [catalog,setCatalog]=useState<Catalog|null>(null)
 const [query,search]=useState(''),[status,setStatus]=useState('')
 const [editing,setEditing]=useState<{asset:string,action:'rename'|'remove'}|null>(null)
 const [name,setName]=useState(''),[pending,setPending]=useState(false)
 const items=catalog?.items.filter(item=>item.name.toLowerCase().includes(query.trim().toLowerCase()))??[]

 async function toggle(){
   setEditing(null);search('');setStatus('')
   if(catalog){setCatalog(null);return}
   setPending(true)
   try{setCatalog(await api('luts'))}catch(e:any){report(e.message)}finally{setPending(false)}
 }
 async function upload(input:HTMLInputElement,directory=false){
   const selection=Array.from(input.files??[])
   input.value=''
   if(!selection.length)return
   const cubes=selection.filter(f=>f.name.toLowerCase().endsWith('.cube'))
   if(!cubes.length){report('请选择 .cube 文件');return}
   const single=!directory&&selection.length===1
   busy('导入 LUT');report('');setEditing(null);search('');setStatus('')
   try{
     const before:Catalog|null=single?null:await api('luts')
     const known=new Set(before?.items.map(i=>i.asset))
     const failed:string[]=[]
     let added=0,duplicates=0
     for(const [index,file] of cubes.entries()){
       if(!single)setStatus(tr('导入 LUT')+' '+(index+1)+' / '+cubes.length)
       try{
         if(file.size>20*1024*1024)throw Error('LUT 超过 20 MiB')
         const form=new FormData();form.append('file',file)
         const look:Look=await api('cube',form)
         if(known.has(look.asset))duplicates++
         else{known.add(look.asset);added++}
         if(single)await apply(look,'导入 LUT')
       }catch(e:any){failed.push(file.name+' · '+tr(e.message))}
     }
     if(catalog||!single)setCatalog(await api('luts'))
     if(!single)setStatus([tr('新增')+' '+added,tr('重复')+' '+duplicates,tr('失败')+' '+failed.length].join(' · '))
     if(failed.length)report(failed[0])
   }catch(e:any){report(e.message)}finally{busy('')}
 }
 async function manage(){
   if(!editing||pending)return
   setPending(true);report('')
   try{
     const {asset,action}=editing
     setCatalog(await api('luts/'+asset+'/'+action,action==='rename'?{name:name.trim()}:{}))
     setEditing(null);search('');setStatus('')
   }catch(e:any){report(e.message)}finally{setPending(false)}
 }
 return <>
   <div className="lutActions">
     <button type="button" disabled={pending} onClick={()=>files.current?.click()} title={tr('单选直接应用，多选仅入库')}><FileUp/>{tr('导入 LUT (.cube)')}</button>
     <button type="button" disabled={pending} aria-expanded={!!catalog} onClick={toggle}><FolderOpen/>{tr('LUT 库')}</button>
   </div>
   <input ref={files} type="file" hidden multiple accept=".cube" onChange={e=>upload(e.currentTarget)}/>
   <input ref={folder} type="file" hidden multiple {...{webkitdirectory:''}} onChange={e=>upload(e.currentTarget,true)}/>
   {catalog&&<section className="lutLibrary" aria-label={tr('本地 LUT 库')} onKeyDown={e=>{
     if(e.key==='Escape'){e.stopPropagation();if(editing)setEditing(null);else toggle()}
   }}>
     <div className="lutToolbar">
       <button type="button" disabled={pending} onClick={()=>folder.current?.click()}><FolderInput/>{tr('导入文件夹')}</button>
       {catalog.canOpen&&<button type="button" title={catalog.folder} onClick={async()=>{
         try{await api('luts/open-folder',{})}catch{report('请复制 LUT 目录路径')}
       }}><FolderOpen/>{tr('打开目录')}</button>}
       <button type="button" title={tr('复制目录')} aria-label={tr('复制目录')} onClick={async()=>{
         try{await navigator.clipboard.writeText(catalog.folder);notify('已复制 LUT 目录')}
         catch{report('请选中下方路径手动复制')}
       }}><Copy/></button>
     </div>
     <input className="lutPath" aria-label={tr('本地目录')} title={catalog.folder} readOnly value={catalog.folder} onFocus={e=>e.target.select()}/>
     {status&&<small role="status">{status}</small>}
     {catalog.items.length>0?<div className="lutSearch">
       <Search/><input type="search" aria-label={tr('搜索 LUT')} placeholder={tr('搜索 LUT')} value={query} onChange={e=>{search(e.target.value);setEditing(null)}}/>
       <small>{items.length}</small>
     </div>:<small>{tr('单选直接应用，多选或导入文件夹仅入库。换照片后可在这里复用。')}</small>}
     {catalog.items.length>0&&!items.length&&<small>{tr('未找到匹配的 LUT')}</small>}
     <div className="lutList">
       {items.map(item=>{
         const {asset,name:label}=item
         const active=current?.asset===asset
         const rename=editing?.action==='rename'
         return <div key={asset} className="lutItem">
           {editing?.asset===asset?<div className="lutEdit">
             {!rename&&<small>{tr('仅移出列表，保留文件和已应用的效果。')}</small>}
             <div>
               {rename?<input autoFocus aria-label={tr('LUT 名称')} maxLength={96} value={name} onChange={e=>setName(e.target.value)}
                 onKeyDown={e=>{if(e.key==='Enter'&&name.trim()){e.preventDefault();manage()}}}/>:<span>{label}</span>}
               <button type="button" disabled={pending||(rename&&!name.trim())} title={tr(rename?'保存名称':'确认移出')} onClick={manage}>{rename?<Check/>:tr('确认移出')}</button>
               <button type="button" disabled={pending} title={tr('取消')} onClick={()=>setEditing(null)}><X/></button>
             </div>
           </div>:<>
             <button type="button" className="lutApply" disabled={pending} title={label+' · '+item.filename} aria-pressed={active}
               onClick={()=>apply({asset,name:label,strength:1,afterCustom:true},'应用 LUT')}>
               <span>{label}</span>{active&&<Check/>}
             </button>
             <button type="button" disabled={pending} title={tr('重命名')} aria-label={tr('重命名')+' '+label} onClick={()=>{setEditing({asset,action:'rename'});setName(label)}}><PenLine/></button>
             <button type="button" disabled={pending} title={tr('移出 LUT 库')} aria-label={tr('移出 LUT 库')+' '+label} onClick={()=>setEditing({asset,action:'remove'})}><Minus/></button>
           </>}
         </div>
       })}
     </div>
   </section>}
 </>
}
