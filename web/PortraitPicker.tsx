import React,{useState} from 'react'
import {Check,SquareSlash,Sparkles} from 'lucide-react'
import {BodyPreview} from './BodyPreview'
import {FacePreview} from './FacePreview'
import {DetailPreview} from './DetailPreview'
import {PortraitIcon} from './PortraitIcon'
import {Sl} from './Slider'
import {lang,tr} from './i18n'
import {categories,Category,Choice,pt,sections,Side,sides,skinTile} from './portrait'
import './portrait.css'

type Props={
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
   const card=rows?.some(r=>r.items.includes(label))
   if(!card&&!details?.some(d=>d.label===label))continue
   return <div className="portraitDetail">
     {card?<span className="portraitImage"><Preview category={category} page={page} label={label}/></span>:
       <PortraitIcon group={page} label={label}><DetailPreview group={page} label={label}/></PortraitIcon>}
     {children}
   </div>
 }
 return <>{children}</>
}

// Only the Shape tool collects requests. It never applies an edit.
export function PortraitPicker({current:category,choices,update}:Props){
 const pages=sections[category]
 const [visited,visit]=useState<Partial<Record<Category,string>>>({})
 const page=visited[category]||Object.keys(pages)[0]
 const {rows,details}=pages[page]
 const [side,setSide]=useState<Side>('both')
 const prefix=categories[category]+' · '
 const group=page===categories[category]?page+' · 微调':prefix+page
 const targetsBody=category==='body'
 const draft=choices
 function change(choice:Choice,matches:(c:Choice)=>boolean){
   const index=draft.findIndex(matches)
   const rest=draft.filter(c=>!matches(c))
   if(choice.value)rest.splice(index<0?rest.length:index,0,choice)
   update(category,rest)
 }
 function setCard(name:string,label:string,multi:boolean,value:number){
   change({group:name,label,side:'both',direction:'增强',value},c=>c.group===name&&(!multi||c.label===label))
 }
 function setDetail(label:string,side:Side,value:number,direction:string){
   // A bilateral value supersedes separate sides. Left and right may coexist.
   change({group,label,side,value,direction},c=>c.group===group&&c.label===label&&
     (side==='both'||c.side===side||(c.side==='both'&&value!==0)))
 }
 return <div className="portraitPicker">
   <div className="portraitTitle"><strong>{tr('人像预设')}</strong><small className="presetHint"><Sparkles/>{lang==='zh'?'示意图 · 发送后调整':'Examples · Send to edit'}</small></div>
   <div className="portraitTabs">
    {(Object.keys(categories) as Category[]).map(k=><button key={k} aria-pressed={k===category}
      data-picked={choices.some(c=>c.group.startsWith(categories[k]+' · '))}
      onClick={()=>update(k,(k==='body')===targetsBody?choices:[])}>{pt(categories[k])}</button>)}
   </div>
   {Object.keys(pages).length>1&&<div className="portraitPages" data-category={category}>
    {Object.keys(pages).map(k=><button key={k} aria-pressed={k===page}
      data-picked={draft.some(c=>c.group===prefix+k||pages[k].rows?.some(r=>c.group===prefix+r.name))}
      onClick={()=>visit({...visited,[category]:k})}>{pt(k)}</button>)}
   </div>}
   {rows?.map(({name,items,multi=false})=>{
     const key=prefix+name
     const selected=draft.filter(c=>c.group===key).sort((a,b)=>items.indexOf(a.label)-items.indexOf(b.label))
     return <div className="portraitRow" key={key}>
       {(name!==page||multi)&&<div className="portraitSubtitle">{pt(name)}{multi&&<small>{pt('可多选')}</small>}</div>}
       <div className="portraitGrid">
        {(multi?items:['原图',...items]).map(label=>{
          const original=label==='原图'
          const pressed=original?!selected.length:selected.some(c=>c.label===label)
          return <button className="portraitCard" key={label} aria-label={pt(label)} aria-pressed={pressed}
           onClick={()=>setCard(key,label,multi,original||pressed?0:35)}>
            <span className="portraitImage"><Preview category={category} page={page} label={label}/>
             {pressed&&!original&&<i><Check/></i>}
            </span>
            <span>{pt(label)}</span>
          </button>
        })}
       </div>
       {selected.map(c=><Sl key={c.label} label={pt(c.label)+' · '+pt('强度')} value={c.value} min={1}
         change={v=>setCard(key,c.label,multi,v)}/>)}
     </div>
   })}
   {details&&<div className="portraitDetails">
     {rows&&<div className="portraitSubtitle">{pt('微调')}</div>}
     {details.some(d=>d.paired)&&<div className="portraitSides">
       {(Object.keys(sides) as Side[]).map(k=><button key={k} aria-pressed={side===k}
        data-picked={draft.some(c=>c.group===group&&c.side===k&&details.some(d=>d.label===c.label&&d.paired))}
        onClick={()=>setSide(k)}>{pt(sides[k])}</button>)}
     </div>}
     {details.map(({label,ends,paired})=>{
       const target=paired?side:'both'
       const value=draft.find(c=>c.group===group&&c.label===label&&c.side===target)?.value||0
       const unit=[target==='both'?'':pt(sides[target]),value&&ends?pt(ends[value<0?0:1]):''].filter(Boolean).join(' · ')
       return <div className="portraitDetail" key={label} data-active={!!value} title={ends?.map(pt).join(' ↔ ')}>
         <PortraitIcon group={page} label={label}><DetailPreview group={page} label={label}/></PortraitIcon>
         <Sl label={pt(label)} min={ends?-100:0} value={value} unit={unit}
          change={v=>setDetail(label,target,v,ends?.[v<0?0:1]||'增强')} />
       </div>
     })}
   </div>}
 </div>
}
