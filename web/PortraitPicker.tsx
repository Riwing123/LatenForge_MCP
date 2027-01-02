import React,{useState} from 'react'
import {Check,SquareSlash} from 'lucide-react'
import {BodyPreview} from './BodyPreview'
import {FacePreview} from './FacePreview'
import {DetailPreview} from './DetailPreview'
import {PortraitIcon} from './PortraitIcon'
import {Sl} from './Slider'
import {lang,tr} from './i18n'
import {axisChoice,categories,Category,Choice,Feature,fields,pt,sections,Side,sides,skinTile} from './portrait'
import {Available,AxisValue,setAxis} from './PortraitAxes'
import './portrait.css'

type Props={
 person:number,available:Available,loading:boolean,values:AxisValue[]
 edit:(v:AxisValue[],title:string,commit:boolean)=>void,finish:(title:string)=>void
 current:Category
 choices:Choice[]
 update:(category:Category,choices:Choice[])=>void
}
function Preview({category,page,label}:{category:Category,page:string,label:string}){
 if(label==='原图')return <span className="portraitOriginal"><SquareSlash/></span>
 if(category!=='skin')return <PortraitIcon group={category==='body'?'美体':page} label={label}>
   {category==='body'?<BodyPreview label={label}/>:<FacePreview group={page} label={label}/>}
 </PortraitIcon>
 const tile=skinTile[label]
 return <span aria-hidden="true" className="skinPhoto" style={{
   backgroundPosition:(tile%4)*100/3+'% '+Math.floor(tile/4)*100/3+'%',
   filter:label==='磨砂皮'?'saturate(.8) contrast(.8) brightness(1.08)':undefined
 }}/>
}

// A generated panel owns its bindings. Only reuse matching artwork here.
type PortraitField={category?:Category,section?:string,label?:string}
export function PortraitControl({field,children}:{field:PortraitField,children:React.ReactNode}){
 const {category,section,label}=field
 if(!category||!label)return <>{children}</>
 const pages=sections[category]
 for(const [page,{rows,details}] of Object.entries(pages)){
   if(section&&section!==page)continue
   const card=rows?.some(r=>r.items.some(item=>item.label===label))
   if(!card&&!details?.some(d=>d.label===label))continue
   return <div className="portraitDetail">
     {card?<span className="portraitImage"><Preview category={category} page={page} label={label}/></span>:
       <PortraitIcon group={page} label={label}><DetailPreview group={page} label={label}/></PortraitIcon>}
     {children}
   </div>
 }
 return <>{children}</>
}


const text=(zh:string,en:string)=>lang==='zh'?zh:en
export function PortraitPicker({current:category,choices,update,person,available,loading,values,edit,finish}:Props){
 const pages=sections[category]
 const [visited,visit]=useState<Partial<Record<Category,string>>>({})
 const page=visited[category]||Object.keys(pages)[0]
 const {rows,details}=pages[page]
 const [side,setSide]=useState<Side>('both')
 const [adjusting,adjust]=useState('')
 const prefix=categories[category]+' · '
 const current=values.filter(v=>v.person===person&&fields[v.id]?.body===(category==='body'))
 const picked=[...current.map(axisChoice),...choices]
 const supports=(id:string,side:Side)=>available[id]?.includes(side)
 const active=(id:string,target:Side='both')=>{
   const f=fields[id]
   const held=choices.find(c=>c.group===f.group&&c.label===f.label&&c.side===target)
   return held?.value??current.find(v=>v.id===id&&(v.side===target||v.side==='both'))?.value??0
 }
 function change(item:Feature,target:Side,value:number,commit=false){
   const {id}=item,f=fields[id]
   const next={id,person,value,side:target}
   const same=(v:AxisValue)=>v.person===person&&(v.id===id||
      (f.single&&fields[v.id]?.single&&fields[v.id]?.group===f.group))
   // A preset row and its independent fine controls can share a group.
   const row=rows?.find(r=>r.items.some(i=>i.id===id))
   const pending=choices.filter(c=>c.group!==f.group||(f.single?
       !row?.items.some(i=>i.label===c.label):
       c.label!==f.label||target!=='both'&&c.side!=='both'&&c.side!==target))
   if(!supports(id,target)&&!(value===0&&values.some(same))){
     if(value)pending.push(axisChoice(next))
     update(category,pending)
     return
   }
   if(pending.length!==choices.length)update(category,pending)
   const rest=f.single?values.filter(v=>!same(v)):values
   edit(setAxis(rest,next),pt(page)+' · '+pt(item.label),commit)
 }
 function original(items:Feature[]){
   const key=fields[items[0].id].group
   const keep=values.filter(v=>v.person!==person||fields[v.id]?.group!==key||!fields[v.id]?.single)
   update(category,choices.filter(c=>c.group!==key||!items.some(i=>i.label===c.label)))
   if(keep.length!==values.length)edit(keep,pt(page)+' · '+pt('原图'),true)
 }
 return <div className="portraitPicker directPicker">
   <div className="portraitTitle"><strong>{text('人像调整','Portrait adjustments')}</strong>
    <small>{text('拖动预览，松手保存','Drag to preview · Release to save')}</small>
   </div>
   <div className="portraitTabs">
    {(Object.keys(categories) as Category[]).map(k=><button key={k} aria-pressed={k===category}
      data-picked={picked.some(c=>c.group.startsWith(categories[k]+' · '))}
      onClick={()=>update(k,(k==='body')===(category==='body')?choices:[])}>{pt(categories[k])}</button>)}
   </div>
   {Object.keys(pages).length>1&&<div className="portraitPages" data-category={category}>
    {Object.keys(pages).map(k=><button key={k} aria-pressed={k===page}
      data-picked={picked.some(c=>c.group===prefix+(pages[k].detailGroup??k)||pages[k].rows?.some(r=>c.group===prefix+r.name))}
      onClick={()=>visit({...visited,[category]:k})}>{pt(k)}</button>)}
   </div>}
   <fieldset className="portraitPageControls" disabled={loading}>
   {rows?.map(({name,items,multi})=>{
     const selected=items.filter(i=>active(i.id)||i.id===adjusting)
     return <div className="portraitRow" key={name}>
       {(name!==page||multi)&&<div className="portraitSubtitle">{pt(name)}{multi&&<small>{pt('可多选')}</small>}</div>}
       <div className="portraitGrid">
        {(multi?items:[null,...items]).map(item=>{
          const label=item?.label??'原图'
          const pressed=item?!!active(item.id):!selected.length
          const deferred=item&&!loading&&!supports(item.id,'both')
          return <button className="portraitCard" key={label} aria-label={pt(label)} aria-pressed={pressed} data-feature={item?.id}
            title={deferred?text('当前照片交给 Codex 处理','Needs Codex on this photo'):undefined}
            onClick={()=>item?change(item,'both',pressed?0:35,true):original(items)}>
            <span className="portraitImage"><Preview category={category} page={page} label={label}/>
             {pressed&&item&&<i><Check/></i>}
             {deferred&&<small className="agentTag">Codex</small>}
            </span>
            <span>{pt(label)}</span>
          </button>
        })}
       </div>
       {selected.map(item=><div key={item.id} className="rowStrength">
         {!supports(item.id,'both')&&!loading&&<small>{text('仅记录意图，发送后由 Codex 处理','Send to Codex for this region')}</small>}
         <Sl numeric label={pt(item.label)+' · '+pt('强度')} value={active(item.id)} min={0}
            change={v=>{adjust(item.id);change(item,'both',v)}} finish={()=>{adjust('');finish(pt(item.label))}}/>
       </div>)}
     </div>
   })}
   {details&&<div className="portraitDetails">
     {rows&&<div className="portraitSubtitle">{pt('微调')}</div>}
     {details.some(d=>d.paired)&&<div className="portraitSides">
       {(Object.keys(sides) as Side[]).map(k=><button key={k} aria-pressed={side===k}
        data-picked={details.some(d=>d.paired&&active(d.id,k))}
        onClick={()=>setSide(k)}>{pt(sides[k])}</button>)}
     </div>}
     {details.map(item=>{
       const {id,label,ends,paired}=item
       const target=paired?side:'both'
       const value=active(id,target)
       const mixed=target==='both'&&!value&&current.some(v=>v.id===id&&v.side!=='both')
       const queued=!loading&&!supports(id,target)
       const title=pt(page)+' · '+pt(label)+(target==='both'?'':' · '+pt(sides[target]))
       return <div key={id} data-feature={id} data-active={mixed||!!value} className="directItem">
         <PortraitControl field={{category,section:page,label}}>
          <div className="axisTrack">
           <Sl numeric label={pt(label)} min={ends?-100:0} value={value}
            unit={queued?'Codex':mixed?text('分侧','Split'):value&&ends?pt(ends[value<0?0:1]):''}
            change={v=>change(item,target,v)} finish={()=>finish(title)}/>
           <div className="axisEnds">
             <span data-active={value<0}>{ends?pt(ends[0]):text('原样','Unchanged')}</span>
             {mixed&&<span>{text('左','L')} {active(id,'left')} · {text('右','R')} {active(id,'right')}</span>}
             <span data-active={value>0}>{ends?pt(ends[1]):text('增强','More')}</span>
           </div>
          </div>
         </PortraitControl>
       </div>
     })}
   </div>}
   </fieldset>
   {!loading&&[...rows?.flatMap(r=>r.items)??[],...details??[]].some(i=>!supports(i.id,i.paired?side:'both'))&&
     <p className="help">{text('标有 Codex 的项目当前无法定位，发送后处理。','Items marked Codex need a manual review of this view.')}</p>}
 </div>
}
