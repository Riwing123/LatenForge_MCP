import React,{useEffect,useRef,useState} from 'react'
import {Check,CheckSquare,ChevronLeft,ChevronRight,Film,FolderOpen,HardDrive,Images,RefreshCw,Search,X} from 'lucide-react'
import {lang,tr} from './i18n'
import {api,Doc,Meta} from './api'
import './library.css'

type Source={id:string,name:string,folder:string,bytes:number,modified:number}
type Catalog={total:number,folders:{folder:string,count:number}[],items:Source[]}
type View='catalog'|'filmstrip'|'storage'
type Props={
 docs:Meta[],catalogVersion:number,refresh:()=>Promise<void>,
 choose:(d:Doc)=>void,close:()=>void,upload:()=>void
}
type Confirmation={title:string,description:string,action:string,run:()=>Promise<void>}
type Controls={busy:boolean,execute:(run:()=>Promise<void>)=>void,ask:(confirmation:Confirmation)=>void}
const pageSize=36

function bytes(value:number){
 const units=['B','KiB','MiB','GiB','TiB']
 const n=Math.min(units.length-1,Math.max(0,Math.floor(Math.log2(value||1)/10)))
 return Number((value/1024**n).toFixed(n>2?2:1))+' '+units[n]
}
function count(n:number){return lang==='zh'?n+' 张':n+(n===1?' photo':' photos')}

function Confirm({request,cancel,accept}:{request:Confirmation,cancel:()=>void,accept:()=>void}){
 const ref=useRef<HTMLDialogElement>(null)
 useEffect(()=>{const node=ref.current!;node.showModal();return()=>node.close()},[])
 return <dialog className="libraryConfirm" ref={ref} aria-labelledby="confirmTitle" aria-describedby="confirmMessage"
   onCancel={e=>{e.preventDefault();e.stopPropagation();cancel()}}>
   <h2 id="confirmTitle">{request.title}</h2>
   <p id="confirmMessage">{request.description}</p>
   <div><button onClick={cancel}>{tr('取消')}</button>
     <button className="primary" onClick={accept}>{request.action}</button></div>
 </dialog>
}

export function Library(props:Props){
 const modal=useRef<HTMLDialogElement>(null)
 const [view,setView]=useState<View>('catalog')
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 const [confirm,ask]=useState<Confirmation>()
 useEffect(()=>{const node=modal.current!;node.showModal();return()=>node.close()},[])
 async function execute(run:()=>Promise<void>){
   setError('');setBusy(true)
   try{await run()}catch(e:any){setError(e.message)}finally{setBusy(false)}
 }
 const controls={busy,execute,ask}
 const tabs=[['catalog',Images,'照片目录'],['filmstrip',Film,'底部胶卷'],['storage',HardDrive,'磁盘占用']] as const
 return <dialog className="library" ref={modal} aria-label={tr('照片图库')} onCancel={e=>{e.preventDefault();if(!busy&&!confirm)props.close()}}>
   <header><h2>{tr('本地图库')}</h2>
     <button disabled={busy} title={tr('关闭图库')} onClick={props.close}><X/></button>
   </header>
   <div className="libraryTabs" role="group" aria-label={tr('图库管理')}>
     {tabs.map(([key,Icon,label])=><button key={key} aria-pressed={view===key} disabled={busy}
       onClick={()=>{setView(key);setError('')}}><Icon/>{tr(label)}</button>)}
   </div>
   {error&&<p role="alert" className="libraryError">{tr(error)}</p>}
   {view==='storage'?<Storage {...controls}/>:<Photos key={view} {...props} {...controls} catalog={view==='catalog'}/>}
   {confirm&&<Confirm request={confirm} cancel={()=>ask(undefined)} accept={()=>{ask(undefined);execute(confirm.run)}}/>}
 </dialog>
}

function Photos({catalog,docs,catalogVersion,refresh,choose,upload,close,busy,execute,ask}:Props&Controls&{catalog:boolean}){
 const [q,search]=useState(''),[folder,setFolder]=useState(''),[closed,setClosed]=useState(false)
 const [offset,page]=useState(0),[data,setData]=useState<Catalog>(),[error,setError]=useState('')
 const [selecting,select]=useState(false),[ids,setIds]=useState(new Set<string>())
 const [message,notify]=useState(''),[reload,update]=useState(0)
 const openDocs=docs.filter(i=>!i.closed)
 const filtered=docs.filter(i=>!!i.closed===closed&&i.name.toLowerCase().includes(q.trim().toLowerCase()))
 const total=catalog?data?.total??0:filtered.length
 const items:(Source|Meta)[]=catalog?data?.items||[]:filtered.slice(offset,offset+pageSize)
 const allPage=items.length>0&&items.every(i=>ids.has(i.id))

 useEffect(()=>{
   if(!catalog)return
   const ctl=new AbortController()
   setData(undefined);setError('')
   const t=setTimeout(async()=>{
     try{
       const params=new URLSearchParams({q:q.trim(),folder,offset:String(offset),limit:String(pageSize)})
       const result:Catalog=await api('catalog?'+params,undefined,false,ctl.signal)
       if(ctl.signal.aborted)return
       if(folder&&!result.folders.some(i=>i.folder===folder)){setFolder('');page(0);setIds(new Set());return}
       setData(result)
     }catch(e:any){if(!ctl.signal.aborted)setError(e.message)}
   },q?150:0)
   return()=>{clearTimeout(t);ctl.abort()}
 },[catalog,folder,q,offset,catalogVersion,reload])
 useEffect(()=>{
   if((!catalog||data)&&offset>=total&&offset>0)page(Math.max(0,Math.ceil(total/pageSize)-1)*pageSize)
 },[total,offset,catalog,data])
 function resetFilters(){page(0);setIds(new Set());notify('')}
 function toggle(keys:string[],selected:boolean){
   const next=new Set(ids)
   for(const k of keys)selected?next.add(k):next.delete(k)
   setIds(next)
 }
 async function open(id:string){
   if(closed)await api('filmstrip',{ids:[id],visible:true})
   choose(await api(catalog?'catalog/open/'+id:'doc/'+id,catalog?{}:undefined))
 }
 async function apply(keys:string[]){
   const result=await api(catalog?'catalog/remove':'filmstrip',catalog?{ids:keys}:{ids:keys,visible:closed})
   setIds(new Set());select(false)
   notify(tr(closed?'已恢复':'已移除')+' '+count(result.changed))
   if(catalog)update(v=>v+1)
   else await refresh()
 }
 function remove(clear=false){
   const keys=clear?openDocs.map(i=>i.id):[...ids]
   if(!keys.length)return
   if(closed){execute(()=>apply(keys));return}
   const label=tr(clear?'清空胶卷':catalog?'从图库移除':'从胶卷移除')
   ask({title:label+' · '+count(keys.length),action:label,run:()=>apply(keys),
     description:tr(catalog?'仅移除目录索引。硬盘原片、胶卷和修图记录都会保留，重新索引目录即可找回。':
       '照片将收起到「已收起」，可随时恢复。硬盘原片、修图记录和导出文件都会保留。')})
 }
 const empty=q?'没有找到匹配的照片':catalog?'还没有照片目录。可从本机导入，或用 pc.cmd index 登记照片目录。':closed?'没有收起的照片':'胶卷为空。可从「已收起」恢复照片。'
 return <>
   <div className="libraryFilters">
     {catalog?<select aria-label={tr('照片目录')} value={folder} disabled={busy}
       onChange={e=>{setFolder(e.target.value);resetFilters()}}>
       <option value="">{tr('全部目录')}</option>
       {data?.folders.map(f=><option key={f.folder} value={f.folder}>{f.folder} ({f.count})</option>)}
     </select>:<select aria-label={tr('胶卷范围')} value={closed?'closed':'open'} disabled={busy}
       onChange={e=>{setClosed(e.target.value==='closed');select(false);search('');resetFilters()}}>
       <option value="open">{tr('当前胶卷')} ({openDocs.length})</option>
       <option value="closed">{tr('已收起')} ({docs.length-openDocs.length})</option>
     </select>}
     <label><Search size={16}/><input type="search" placeholder={tr('搜索文件名')} aria-label={tr('搜索文件名')}
       disabled={busy} value={q} onChange={e=>{search(e.target.value);resetFilters()}}/></label>
   </div>
   <div className="libraryActions" data-selecting={selecting}>
    {selecting?<><button onClick={()=>{select(false);setIds(new Set())}} disabled={busy}>{tr('取消')}</button>
      <button onClick={()=>toggle(items.map(i=>i.id),!allPage)} disabled={busy||!items.length}>{tr(allPage?'取消本页':'全选本页')}</button>
      <button className="libraryAction" disabled={!ids.size||busy} onClick={()=>remove()}>{tr(closed?'恢复所选':'移除所选')} ({ids.size})</button></>
    :<><span>{count(total)}</span>
      {!catalog&&!closed&&<button onClick={()=>remove(true)} disabled={busy||!openDocs.length}>{tr('清空胶卷')}</button>}
      <button className="libraryAction" disabled={busy||!items.length} onClick={()=>{select(true);notify('')}}><CheckSquare/>{tr('多选')}</button></>}
   </div>
   <div className="contact" key={offset} aria-busy={busy}>
     {error?<p role="alert" className="help">{tr(error)}</p>:catalog&&!data?<p className="help">{tr('正在读取照片…')}</p>:
      !items.length?<div className="help"><p>{tr(empty)}</p>
        {!catalog&&!closed&&!q&&docs.length>0&&<button className="soft" onClick={()=>{setClosed(true);select(false);resetFilters()}}>{tr('查看已收起')}</button>}
      </div>:items.map(i=>
       <button key={i.id} title={'folder' in i?i.folder+'\\'+i.name:i.name} disabled={busy}
         aria-pressed={selecting?ids.has(i.id):undefined} aria-label={i.name}
         onClick={()=>selecting?toggle([i.id],!ids.has(i.id)):execute(()=>open(i.id))}>
         <img loading="lazy" alt="" src={'modified' in i?'/api/catalog/thumb/'+i.id+'?v='+i.modified:'/api/thumb/'+i.id}
           onError={e=>{e.currentTarget.style.visibility='hidden'}}/>
         {selecting&&<i aria-hidden="true">{ids.has(i.id)&&<Check size={15}/>}</i>}
         <span>{i.name}</span><small>{'bytes' in i?bytes(i.bytes):i.w+'×'+i.h}</small>
       </button>)}
   </div>
   {closed&&!selecting&&!!items.length&&<p className="libraryHint">{tr('点击照片即可恢复到胶卷并打开。')}</p>}
   <footer>
     <button disabled={busy} title={tr('导入本机文件')} onClick={()=>{close();upload()}}><FolderOpen/><span>{tr('导入本机文件')}</span></button>
     <span role="status">{busy?tr('正在处理'):message}</span>
     <button disabled={busy||!offset} onClick={()=>page(offset-pageSize)} title={tr('上一页')}><ChevronLeft/></button>
     <span>{Math.floor(offset/pageSize)+1} / {Math.max(1,Math.ceil(total/pageSize))}</span>
     <button disabled={busy||offset+pageSize>=total} onClick={()=>page(offset+pageSize)} title={tr('下一页')}><ChevronRight/></button>
   </footer>
 </>
}

const groups=[
 ['objects','修图素材','#ef906c'],['originals','导入的原片副本','#b7a1df'],['exports','已导出文件','#84b5da'],
 ['cache','缓存','#79c5a7'],['other','其他工程文件','#93959e']
] as const
type Usage={total:number,free:number,reclaimable:number,count:number,skipped:number,sizes:Record<string,number>}
type Result={removed:number,freed:number,skipped:number}
function Storage({busy,ask}:Controls){
 const [data,setData]=useState<Usage>(),[result,setResult]=useState<Result>()
 const [error,setError]=useState(''),[reload,update]=useState(0)
 useEffect(()=>{
   const ctl=new AbortController()
   setError('');setData(undefined)
   api('storage',undefined,false,ctl.signal).then(setData).catch(e=>{if(!ctl.signal.aborted)setError(e.message)})
   return()=>ctl.abort()
 },[reload])
 function clear(){
   if(!data)return
   ask({title:tr('清理缓存')+' · '+bytes(data.reclaimable),action:tr('清理缓存'),
     description:tr('仅清理可重新生成的缩略图、预览和分析缓存。原片、修图记录及导出文件都会保留。下次打开照片可能稍慢。'),
     async run(){
       setResult(await api('storage/clear-cache',{confirm:true}))
       update(v=>v+1)
     }})
 }
 return <div className="libraryStorage"><div>
   <div className="storageHeading"><h2>{tr('当前工程占用')}</h2>
     <button title={tr('刷新占用')} disabled={busy} onClick={()=>{setResult(undefined);update(v=>v+1)}}><RefreshCw/></button></div>
   {error?<p role="alert">{tr(error)}</p>:!data?<p role="status">{tr('正在统计…')}</p>:<>
     <strong>{bytes(data.total)}</strong>
     <p>{tr('所在磁盘可用')} {bytes(data.free)}</p>
     <div className="storageBar" aria-hidden="true">{groups.map(([key,,color])=>
       <i key={key} style={{background:color,flexGrow:data.sizes[key]}}/>)}</div>
     <dl>{groups.map(([key,label,color])=><div key={key}>
       <dt><i style={{background:color}}/>{tr(label)}</dt><dd>{bytes(data.sizes[key])}</dd>
     </div>)}</dl>
     <p>{tr('仅统计当前工程目录，不含外部链接的原片。')}</p>
     {data.skipped>0&&<p>{tr('已跳过链接或无法读取的项目')} · {data.skipped}</p>}
     <div className="cacheActions">
       <div><b>{tr('可清理')} {bytes(data.reclaimable)}</b><p>{tr('缩略图、预览和分析缓存可按需重建。')}</p></div>
       <button className="primary" onClick={clear} disabled={!data.count||busy}>{tr('清理缓存')}</button>
     </div>
   </>}
   <p role="status">{busy?tr('正在处理'):result&&<>{tr('已清理')} {result.removed} {tr('个文件')} · {tr('释放')} {bytes(result.freed)}
     {!!result.skipped&&<> · {tr('占用中或无法清理')} {result.skipped}</>}</>}</p>
 </div></div>
}
