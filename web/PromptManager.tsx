import {useEffect,useRef,useState} from 'react'
import {ArrowLeft,Check,ChevronDown,ExternalLink,FileText,LockKeyhole,RefreshCw,RotateCcw} from 'lucide-react'
import {api} from './api'
import {lang,tr} from './i18n'
import {guideEn,policyEn} from './toolGuide.en'
import {AestheticPreferences,indexError,type Aesthetics} from './AestheticPreferences'
import './prompts.css'

type Settings={revision:number,instructions:string}
type Tool={
 group:'repair'|'raw'|'color'|'mask'|'portrait'|'support', name:string, purpose:string, url:string,
 when:string, input:string, output:string, avoid:string, fallback:string,
 status:'loaded'|'installed'|'missing', missing:string[], call:string
}
type Snapshot={settings:Settings,aesthetics:Aesthetics,original:string,protocol:string,toolPolicy:string,tools:Tool[]}
type Props={visible:boolean,close:()=>void,photo?:string,language:React.ReactNode}
const t=(zh:string,en:string)=>lang==='zh'?zh:en
const limit=12000
const descriptions:Record<string,string>={
 'OpenCV · 局部修复':'Repair blemishes, dust and fine scratches from nearby pixels',
 'OpenCV · 引导滤波':'Align an existing mask with brightness edges',
 RawTherapee:'Develop float masters and apply PP3 recipes',
 'Little CMS 2':'Convert ICC profiles, proof print colors and inspect gamut, clipping and color differences',
 LibRaw:'Inspect sensor black and white levels, histograms and clipping',
 'HQ-SAM':'Select a subject with positive points, negative points or a box',
 ViTMatte:'Refine fine hair and translucent edges of an existing mask',
 'MediaPipe · 人像分割':'Separate people, hair, skin, clothing and accessories',
 'MediaPipe · 人脸关键点':'Locate facial features and contours for local reshaping',
 'MediaPipe · 姿态关键点':'Locate joints for pose and proportion edits',
 'ONNX Runtime':'Run segmentation and matting models locally',
 PyOpenCL:'Accelerate grading, layer blending and masks on a GPU',
 aggdraw:'Rasterize vector paths into masks',
 Pillow:'Handle ICC profiles and image codecs',
 tifffile:'Write and verify high bit-depth TIFF files'
}
const names:Record<string,string>={
 'OpenCV · 局部修复':'OpenCV · Local repair',
 'OpenCV · 引导滤波':'OpenCV · Guided filter',
 'MediaPipe · 人像分割':'MediaPipe · Segmentation',
 'MediaPipe · 人脸关键点':'MediaPipe · Face landmarks',
 'MediaPipe · 姿态关键点':'MediaPipe · Pose landmarks'
}
function ToolList({items,showCalls}:{items:Tool[],showCalls:boolean}){
 const labels={loaded:t('已加载','Loaded'),installed:t('已安装','Installed'),missing:t('缺失','Missing')}
 const fields=[['when',t('适用','Use for')],['input',t('输入','Input')],['output',t('结果','Result')],['avoid',t('限制','Limits')],['fallback',t('备选','Fallback')]] as const
 return <ul className="pm-tools">{items.map(tool=><li key={tool.name}>
  <div className="pm-tool">
   <a href={tool.url} target="_blank" rel="noopener noreferrer" title={tool.url}>
    {t(tool.name,names[tool.name]||tool.name)}<ExternalLink/>
   </a>
   <span data-status={tool.status}>{labels[tool.status]}</span>
  </div>
  <details className="pm-guide">
   <summary>{t(tool.purpose,descriptions[tool.name]||tool.purpose)}<ChevronDown/></summary>
   <dl>{fields.map(([key,label],index)=><div key={key}>
    <dt>{label}</dt>
    <dd>{t(tool[key],guideEn[tool.name]?.[index]||tool[key])}</dd>
   </div>)}</dl>
  </details>
  {tool.missing.length>0&&<p className="pm-warning">{t('缺少 ','Requires ')}{tool.missing.join(' · ')}</p>}
  {showCalls&&tool.call&&<code>{tool.call}</code>}
 </li>)}</ul>
}

function LocalTools({tools,policy,reload,loading}:{tools:Tool[],policy:string,reload:()=>void,loading:boolean}){
 const [showCalls,setCalls]=useState(false)
 const direct=tools.filter(t=>t.call)
 const count=direct.filter(t=>t.status!=='missing').length
 const groups=[['repair',t('局部清理','Cleanup')],['raw',t('RAW 显影与检查','RAW development')],['color',t('色彩管理','Color management')],['mask',t('选区与抠图','Selection and matting')],['portrait',t('人像分析','Portrait analysis')]]
 return <section className="pm-inventory" aria-labelledby="pm-tools-title">
  <div className="pm-heading">
   <h2 id="pm-tools-title">{t('本地开源工具','Local open-source tools')}</h2>
   <button onClick={reload} disabled={loading} aria-label={t('刷新工具状态','Refresh tool status')} title={t('刷新工具状态','Refresh tool status')}><RefreshCw/></button>
  </div>
  <div className="pm-summary">
   <span>{t('已检测到','Detected')} {count} / {direct.length} {t('项修图功能','editing capabilities')}</span>
   <label><input type="checkbox" checked={showCalls} onChange={e=>setCalls(e.target.checked)}/>{t('显示接口','Show API')}</label>
  </div>
  <div className="pm-catalog">
   <details className="pm-policy">
    <summary><LockKeyhole/>{t('本地优先，按需使用 ImageGen','Local tools first · ImageGen as needed')}<ChevronDown/></summary>
    <p>{t(policy,policyEn)}</p>
   </details>
   {groups.map(([id,title])=><section key={id}>
    <h3>{title}</h3>
    <ToolList items={direct.filter(t=>t.group===id)} showCalls={showCalls}/>
   </section>)}
   <details className="pm-support">
    <summary>{t('推理、渲染与输出','Inference, rendering and output')}<ChevronDown/></summary>
    <p>{t('这些组件由工作台自动调用。','The studio uses these components automatically.')}</p>
    <ToolList items={tools.filter(t=>t.group==='support')} showCalls={false}/>
   </details>
   <p className="pm-footnote">{t('按本机文件和已加载的组件判断。刷新不会启动模型或下载文件。','Status comes from local files and loaded components. Refresh never starts models or downloads files.')}</p>
  </div>
 </section>
}

export function PromptManager({visible,close,photo,language}:Props){
 const title=useRef<HTMLHeadingElement>(null)
 const [data,setData]=useState<Snapshot>()
 const [draft,setDraft]=useState<Settings>()
 const [preferences,showPreferences]=useState(false)
 const [styleDraft,setStyleDraft]=useState<Aesthetics>()
 const [saving,setSaving]=useState(false)
 const [loading,setLoading]=useState(false)
 const [error,setError]=useState('')
 const [retry,setRetry]=useState(0)
 const [confirm,setConfirm]=useState(false)
 useEffect(()=>{
  if(!visible)return
  title.current?.focus({preventScroll:true})
  setConfirm(false)
  let pending:AbortController|undefined
  const read=async()=>{
   pending?.abort()
   const {signal}=pending=new AbortController()
   setLoading(true)
   try{
    const next:Snapshot=await api('prompts',undefined,false,signal)
    if(!next.settings.instructions||!next.original||!next.protocol||!next.toolPolicy||!next.aesthetics)throw Error(t('请重启工作台服务以加载新版工作指令。','Restart the studio to load project instructions.'))
    if(!signal.aborted){
     setData(old=>old?{...next,
      settings:old.settings.revision>next.settings.revision?old.settings:next.settings,
      aesthetics:old.aesthetics.revision>next.aesthetics.revision?old.aesthetics:next.aesthetics
     }:next)
     setError('')
    }
   }catch(e:any){if(!signal.aborted)setError(e.message)}
   finally{if(!signal.aborted)setLoading(false)}
  }
  read()
  window.addEventListener('pc-prompts',read)
  window.addEventListener('focus',read)
  return ()=>{pending?.abort();window.removeEventListener('pc-prompts',read);window.removeEventListener('focus',read)}
 },[visible,retry])
 const value=draft||data?.settings
 const style=styleDraft||data?.aesthetics
 const activeDraft=preferences?styleDraft:draft
 const conflict=preferences?style?.revision!==data?.aesthetics.revision:value?.revision!==data?.settings.revision
 const invalid=preferences?indexError(style?.references||[]):
  (!value?.instructions.trim()||value.instructions.length>limit?t('工作指令不能为空','Instructions cannot be empty'):'')
 function edit(instructions:string){
  setConfirm(false)
  if(value&&data)setDraft(instructions===data.settings.instructions?undefined:{...value,instructions})
 }
 async function save(){
  if(!activeDraft||saving||conflict||invalid)return
  setSaving(true);setError('');setConfirm(false)
  try{
   if(preferences){
    const result:Aesthetics=await api('prompts/aesthetics',styleDraft)
    setData(old=>old&&old.aesthetics.revision<=result.revision?{...old,aesthetics:result}:old)
    setStyleDraft(undefined)
   }else{
    const result=await api('prompts',draft)
    setData(old=>old&&old.settings.revision<=result.settings.revision?{...old,settings:result.settings}:old)
    setDraft(undefined)
   }
  }catch(e:any){setError(e.message)}
  finally{setSaving(false)}
 }
 useEffect(()=>{
  if(!visible)return
  const shortcut=(e:KeyboardEvent)=>{
   if(e.isComposing||e.defaultPrevented)return
   if(e.key==='Escape'){e.preventDefault();if(confirm)setConfirm(false);else close()}
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();save()}
  }
  window.addEventListener('keydown',shortcut)
  return ()=>window.removeEventListener('keydown',shortcut)
 })
 if(!visible)return null
 const reload=()=>setRetry(n=>n+1)
 return <main className="promptManager" aria-labelledby="pm-title">
  <div className="pm-top">
   <div className="pm-brand"><img width="26" height="26" src="/assets/aperture.svg" alt=""/>Latent Forge</div>
   <h1 id="pm-title" ref={title} tabIndex={-1}>{tr('系统提示词')}</h1>
   {language}
   <button className="pm-return" onClick={close}>
    <ArrowLeft/>{photo?t('返回修图','Back to editor'):t('返回工作台','Back to studio')}<kbd aria-hidden="true">Esc</kbd>
   </button>
  </div>
  <div className="pm-scroll">
   {error&&<div className="pm-error" role="alert">{error}<button onClick={reload}><RefreshCw/>{t('重新加载','Reload')}</button></div>}
   {value&&style&&data?<div className="pm-page">
    <section className="pm-writing">
     <div className="pm-heading">
      <div className="pm-sections" role="group" aria-label={t('编辑栏目','Editors')}>
       <button aria-pressed={!preferences} data-dirty={!!draft} disabled={saving}
        onClick={()=>{showPreferences(false);setConfirm(false)}}>{t('项目基础工作指令','Project instructions')}</button>
       <button aria-pressed={preferences} data-dirty={!!styleDraft} disabled={saving}
        onClick={()=>{showPreferences(true);setConfirm(false)}}>{t('审美偏好','Aesthetic preferences')}</button>
      </div>
      {!preferences&&(confirm?<div className="pm-confirm">
       <button onClick={()=>setConfirm(false)}>{t('取消','Cancel')}</button>
       <button onClick={()=>edit(data.original)} disabled={saving||conflict}>{t('确认恢复','Confirm reset')}</button>
      </div>:<button onClick={()=>setConfirm(true)} disabled={saving||conflict||value.instructions===data.original}>
       <RotateCcw/>{t('恢复默认','Reset to default')}
      </button>)}
     </div>
     {preferences?<AestheticPreferences value={style} saving={saving}
      change={next=>setStyleDraft(JSON.stringify(next)===JSON.stringify(data.aesthetics)?undefined:next)}/>:<>
     <p className="pm-summary">{confirm?t('恢复会替换编辑框中的内容，保存后生效。','Reset replaces the draft. Save to apply it.'):t('整个工作台共用。保存后从下一次修图开始生效。','Shared across the studio. Saved changes apply to new edits.')}</p>
     <div className="pm-editor">
      <textarea id="pm-text" aria-label={t('项目基础工作指令','Project instructions')} aria-describedby="pm-format" value={value.instructions} spellCheck={false}
       maxLength={limit} readOnly={saving} onChange={e=>edit(e.target.value)}/>
      <div className="pm-format" id="pm-format">
       <FileText/>Markdown
       <span>{value.instructions.length.toLocaleString()} / {limit.toLocaleString()}</span>
      </div>
     </div>
     <details className="pm-protocol">
      <summary><LockKeyhole/>{t('工作台协议','Studio protocol')}<span>{t('原片保护、ImageGen 与接管规则 · 只读','Originals, ImageGen and handoff · Read only')}</span><ChevronDown/></summary>
      <div tabIndex={0}>{data.protocol}</div>
     </details>
     </>}
    </section>
    <LocalTools tools={data.tools} policy={data.toolPolicy} reload={reload} loading={loading}/>
   </div>:!error&&<p role="status">{t('正在读取工作指令…','Loading instructions…')}</p>}
  </div>
  {data&&<div className="pm-bottom"><div className="pm-actions">
   <div role="status">
    {saving?t('正在保存…','Saving…'):conflict?<span className="pm-warning">{t('其他窗口已更新，已保留本地草稿。','Changed elsewhere. Your draft is kept.')}</span>:
     activeDraft?<span className="pm-warning">{invalid||t('有未保存的修改','Unsaved changes')}</span>:
     (draft||styleDraft)?<span className="pm-warning">{draft?t('工作指令尚未保存','Unsaved instructions'):t('审美偏好尚未保存','Unsaved preferences')}</span>:
     <span className="pm-saved"><Check/>{t('已保存','Saved')}</span>}
   </div>
   {activeDraft&&<button disabled={saving} onClick={()=>{if(preferences)setStyleDraft(undefined);else setDraft(undefined);setError('');setConfirm(false)}}>
    {conflict?t('载入新版本','Load latest'):t('放弃修改','Discard changes')}
   </button>}
   <button className="pm-primary" disabled={!activeDraft||saving||conflict||!!invalid} onClick={save} aria-keyshortcuts="Control+S">
    {preferences?t('保存偏好','Save preferences'):t('保存修改','Save changes')}<kbd aria-hidden="true">Ctrl+S</kbd>
   </button>
  </div></div>}
 </main>
}
