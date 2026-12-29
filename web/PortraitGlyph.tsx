// The same 40-unit drawing area is used on tall and short cards.
export type Drawing = [outline:string, guide?:string, solid?:string]

export function PortraitGlyph({art:[outline,guide,solid]}:{art:Drawing}){
 return <svg className="portraitGlyph" viewBox="0 0 40 40" aria-hidden="true" focusable="false">
   {guide&&<path className="guide" d={guide}/>}
   {outline&&<path d={outline}/>}
   {solid&&<path d={solid} fill="currentColor" stroke="none"/>}
 </svg>
}
