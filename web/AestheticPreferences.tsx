import {useRef,useState} from 'react'
import {FileText,ImagePlus,Plus,Search,Trash2} from 'lucide-react'
import {lang} from './i18n'

type Example={id?:number,address:string,note:string}
export type Aesthetics={revision:number,text:string,references:Example[]}
const t=(zh:string,en:string)=>lang==='zh'?zh:en
const maxRefs=50
const textLimit=4000

function cleanPath(s:string){
 return s.trim().replace(/^"(.*)"$/,'$1').trim()
}

export function indexError(refs:Example[]){
 const seen=new Set<string>()
 for(const [i,ref] of refs.entries()){
  const address=cleanPath(ref.address)
  const name=t('第 '+(i+1)+' 条例图','Reference '+(i+1))
  if(!address)return name+t('缺少地址',' needs an address')
  if(address.length>2048)return name+t('地址过长',' has a long address')
  let key=address
  if(/^https?:\/\//i.test(address)){
   try{
    const u=new URL(address)
    if(u.username||u.password||/[\s\\]/.test(address)||u.port==='0')throw Error()
    key=u.href
   }catch{return name+t('网址无效',' has an invalid URL')}
  }else if(/^[a-z]:[\\/]/i.test(address))key=address.toLowerCase().replaceAll('/','\\')
  else if(!/^\/[^/]/.test(address))return name+t('需要图片绝对路径或网址',' needs an absolute path or URL')
  if(seen.has(key))return name+t('地址重复',' is a duplicate')
  seen.add(key)
 }
 return ''
}

type Props={value:Aesthetics,change:(value:Aesthetics)=>void,saving:boolean}
export function AestheticPreferences({value,change,saving}:Props){
 const {text,references:refs}=value
 const [search,setSearch]=useState('')
 const [notice,setNotice]=useState('')
 const editor=useRef<HTMLTextAreaElement>(null)
 const list=useRef<HTMLDivElement>(null)
 const query=search.trim().toLowerCase()
 const ids=new Set(refs.map(ref=>ref.id))
 const missing=[...new Set(Array.from(text.matchAll(/#([1-9]\d*)(?![\da-zA-Z])/g),m=>Number(m[1])))]
  .filter(id=>!ids.has(id))
 const rows=refs.map((ref,i)=>({ref,i})).filter(({ref})=>!query||
   ('#'+(ref.id??'')+' '+ref.note+' '+ref.address).toLowerCase().includes(query))
 function update(references:Example[]){
  setNotice('')
  change({...value,references})
 }
 function patch(index:number,data:Partial<Example>){
  update(refs.map((r,i)=>i===index?{...r,...data}:r))
 }
 function add(){
  setSearch('')
  update([...refs,{address:'',note:''}])
  requestAnimationFrame(()=>list.current?.querySelector<HTMLInputElement>('[data-address="'+refs.length+'"]')?.focus())
 }
 function paste(e:React.ClipboardEvent<HTMLInputElement>,index:number){
  const raw=e.clipboardData.getData('text/plain').trim()
  const addresses=raw.split(/\r?\n|(?<=")\s*(?=")/).map(cleanPath).filter(Boolean)
  if(addresses.length<2)return
  e.preventDefault()
  if(refs.length-1+addresses.length>maxRefs||addresses.some(s=>s.length>2048)){
   setNotice(t('最多 50 张例图，每个地址限 2,048 字符。','Use up to 50 images and 2,048 characters per address.'))
   return
  }
  setSearch('')
  update([...refs.slice(0,index),{...refs[index],address:addresses[0]},
   ...addresses.slice(1).map(address=>({address,note:''})),...refs.slice(index+1)])
 }
 function insert(id:number){
  const el=editor.current
  if(!el)return
  const start=el.selectionStart,end=el.selectionEnd
  const tag=(start&&!/\s/.test(text[start-1])?' ':'')+'#'+id+' '
  const next=text.slice(0,start)+tag+text.slice(end)
  if(next.length>textLimit)return
  change({...value,text:next})
  el.focus()
  requestAnimationFrame(()=>el.setSelectionRange(start+tag.length,start+tag.length))
 }
 return <div className="pm-preferences">
  <p className="pm-summary">{t('整个工作台共用，本次修图要求优先。可自行填写，也可在对话中请 Codex 代填。','Shared across the studio. Write here or ask Codex in chat. Your current request takes priority.')}</p>
  <div className="pm-editor">
   <textarea ref={editor} id="pm-aesthetics" aria-label={t('审美偏好','Aesthetic preferences')} spellCheck={false}
    placeholder={t('写下喜欢的色彩、光影和质感，或希望避免的效果。可留空。','Describe the colors, lighting and textures you like or want to avoid. Optional.')}
    maxLength={textLimit} readOnly={saving} value={text} onChange={e=>change({...value,text:e.target.value})}/>
   <div className="pm-format"><FileText/>Markdown<span>{text.length.toLocaleString()} / {textLimit.toLocaleString()}</span></div>
  </div>
  {missing.length>0&&<p className="pm-warning" role="status">
   {t('索引里找不到这些编号，请核对引用。','Check the references missing from the index.')} {missing.map(id=>'#'+id).join('  ')}
  </p>}
  <div className="pm-ref-heading">
   <h3>{t('例图索引','Reference images')} <span>{refs.length} / {maxRefs}</span></h3>
   {refs.length>0&&<button disabled={saving||refs.length>=maxRefs} onClick={add}><Plus/>{t('添加例图','Add reference')}</button>}
  </div>
  <p className="pm-ref-info">{t('保存后可点击编号插入引用。只登记地址，偏好与索引会随修图请求发送给 Codex。','Click a saved number to cite it. Codex receives your preferences and index with each edit, without image uploads.')}</p>
  {refs.length===0?<button className="pm-add-ref" aria-label={t('添加例图','Add reference')} disabled={saving} onClick={add}>
   <ImagePlus/><strong>{t('添加例图','Add reference')}</strong>
   <span>{t('支持本地图片路径或网址，可一次粘贴多行','Use local image paths or URLs. Paste multiple lines to add a batch.')}</span>
  </button>:<>
   {(refs.length>3||search)&&<label className="pm-ref-search"><Search/>
    <input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder={t('搜索编号、说明或地址','Filter by number, note or address')}/>
   </label>}
   {notice&&<p role="alert" className="pm-warning">{notice}</p>}
   <div className="pm-reference-list" ref={list}>
    {!rows.length&&<p>{t('没有匹配的例图','No matching references')}</p>}
    {rows.map(({ref,i})=>{
     const id=ref.id
     const remove=t('移除例图','Remove reference')+' '+(id?'#'+id:i+1)
     const cite=t('插入引用','Insert reference')+' #'+id
     return <div key={id??'new'+i} className="pm-ref">
      {id?<button className="pm-ref-number" aria-label={cite} title={cite} onClick={()=>insert(id)} disabled={saving}>#{id}</button>:
       <span className="pm-ref-new">{t('新增','New')}</span>}
      <div>
       <input aria-label={t('例图地址','Image address')+' '+(i+1)} data-address={i} readOnly={saving} maxLength={2048}
        placeholder={t('粘贴本地绝对路径或 https:// 图片地址','Absolute image path or https:// URL')}
        value={ref.address} title={ref.address} onChange={e=>patch(i,{address:e.target.value})}
        onPaste={e=>paste(e,i)} spellCheck={false}/>
       <input aria-label={t('例图说明','Reference note')+' '+(i+1)} readOnly={saving} maxLength={160}
        placeholder={t('说明（可选） · 希望参考哪些细节','Optional note · What should Codex look at?')}
        value={ref.note} onChange={e=>patch(i,{note:e.target.value})}/>
      </div>
      <button className="pm-remove" aria-label={remove} title={remove} disabled={saving}
       onClick={()=>{setSearch('');update(refs.filter((_,j)=>i!==j))}}><Trash2/></button>
     </div>
    })}
   </div>
  </>}
 </div>
}
