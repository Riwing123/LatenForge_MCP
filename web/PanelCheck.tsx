import {useState} from 'react'
import {LoaderCircle,ScanLine} from 'lucide-react'
import {api,Doc,PanelReview} from './api'
import {tr} from './i18n'

export function PanelCheck({doc,change,receive,report}:{
 doc:Doc,change:(stage:string)=>void,receive:(review:PanelReview)=>void,report:(error:string)=>void
}){
 const [running,setRunning]=useState(false)
 const op=doc.state.custom
 const stage=op.toneStage??'before'
 const review=doc.panelReview
 const sensitive=op.panelHints?.sensitiveTo?.some((v:string)=>v==='color'||v==='luminance')
 const suggest=stage==='before'&&(review?.suggestAfter||doc.panelSuggestAfter)
 const warning=!!review?.flags.length
 async function check(){
   setRunning(true)
   try{receive(await api('panel-review/'+doc.meta.id,{base:doc.rev}))}
   catch(e:any){report(e.message)}finally{setRunning(false)}
 }
 return <div className="panelCheck">
   <div>
     <label>{tr('整体调色')}
       <select aria-label={tr('整体调色顺序')} value={stage} onChange={e=>change(e.currentTarget.value)}>
         <option value="before">{tr('算法前')}</option>
         <option value="after">{tr('算法后')}</option>
       </select>
     </label>
     <button type="button" title={tr('在小图上试调，不改变照片')} onClick={check} disabled={running}>
       {running?<LoaderCircle className="spin"/>:<ScanLine/>}{tr('试调检查')}
     </button>
   </div>
   <div aria-live="polite">
     {warning&&<small className="risk">{tr('试调时出现疑似直边色块。')}</small>}
     {suggest&&<small>{tr('建议将整体调色放在算法后，保留算法的输入颜色。')}</small>}
     {!review&&!suggest&&stage==='before'&&sensitive&&<small>{tr('此算法依赖输入颜色或亮度，可先试调检查。')}</small>}
     {review?.status==='incomplete'&&<small>{tr('试调检查未完成。')}</small>}
     {review?.status==='ok'&&!suggest&&<small>{tr('小图试调未发现新增直边色块。')}</small>}
   </div>
 </div>
}
