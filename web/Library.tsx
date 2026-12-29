import {tr} from './i18n'
import React,{useEffect,useState,useRef} from 'react'
import {X,Search,ChevronLeft,ChevronRight,FolderOpen} from 'lucide-react'
import {api,Doc} from './api'
type Catalog={total:number,folders:{folder:string,count:number}[],items:{id:string,name:string,folder:string,ext:string,modified:number,bytes:number}[]}
export function Library({choose,close,upload}:{choose:(d:Doc)=>void,close:()=>void,upload:()=>void}){
 const [q,S]=useState(''),[folder,F]=useState(''),[offset,O]=useState(0)
 const [data,D]=useState<Catalog|null>(null),[busy,B]=useState(''),[error,E]=useState('')
 const modal=useRef<HTMLDialogElement>(null)
 const step=36
 useEffect(()=>{modal.current?.showModal()},[])
 useEffect(()=>{
    const ctl=new AbortController()
    const t=setTimeout(()=>{
     const args=new URLSearchParams({folder,q,offset:String(offset),limit:String(step)})
     api('catalog?'+args,undefined,false,ctl.signal).then(c=>{D(c);E('')}).catch(e=>{if(!ctl.signal.aborted)E(e.message)})
    },120)
    return()=>{clearTimeout(t);ctl.abort()}
 },[q,folder,offset])
 async function open(id:string,name:string){
   if(busy)return
   B('正在打开 '+name)
   try{choose(await api('catalog/open/'+id,{}))}catch(e:any){E(e.message);B('')}
 }
 return <dialog className="library" ref={modal} onCancel={e=>{e.preventDefault();if(!busy)close()}} aria-label={tr("照片图库")}>
    <header><h2>{tr("本地图库")}</h2><span>{data?.total??0}{tr(" 张")}</span><button disabled={!!busy} title={tr("关闭图库")} onClick={close}><X/></button></header>
    <div className="filters">
     <select aria-label={tr("照片目录")} value={folder} onChange={e=>{F(e.target.value);O(0)}}>
      <option value="">{tr("全部目录")}</option>
      {data?.folders.map(f=><option key={f.folder} value={f.folder}>{f.folder} ({f.count})</option>)}
     </select>
     <label><Search size={17}/><input type="search" placeholder={tr("搜索文件名")} value={q} onChange={e=>{S(e.target.value);O(0)}}/></label>
    </div>
    <div className="contact" key={offset+folder+q}>
     {data?.items.map(i=><button key={i.id} onClick={()=>open(i.id,i.name)} disabled={!!busy} title={i.folder+'\\'+i.name}>
      <img loading="lazy" src={'/api/catalog/thumb/'+i.id+'?v='+i.modified} alt="" onError={e=>{e.currentTarget.style.visibility='hidden'}}/>
      <span>{i.name}</span><small>{(i.bytes/1048576).toFixed(1)} MB</small>
     </button>)}
     {data&&!data.total&&<p className="help">{tr(q?'没有找到匹配的照片':'还没有照片目录。可从本机导入，或用 pc.cmd index 登记照片目录。')}</p>}
    </div>
    <footer><button disabled={!!busy} onClick={()=>{close();upload()}}><FolderOpen/>{tr("导入本机文件")}</button>
     <span role="status">{error||busy||((Math.floor(offset/step)+1)+' / '+Math.max(1,Math.ceil((data?.total||0)/step)))}</span>
     <button disabled={!!busy||offset<=0} onClick={()=>O(offset-step)} title={tr("上一页")}><ChevronLeft/></button>
     <button disabled={!!busy||offset+step>=(data?.total||0)} onClick={()=>O(offset+step)} title={tr("下一页")}><ChevronRight/></button>
    </footer>
 </dialog>
}
