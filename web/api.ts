export type Point={x:number,y:number,dx:number,dy:number,r:number,name:string}
export type Stroke={kind:'brush'|'polygon'|'path',radius:number,mode:'add'|'subtract',points:[number,number][],path?:string,opacity?:number}
export type Mask={label:string,asset:string|null,feather:number,invert:boolean,strokes:Stroke[]}
export type Layer={mask:Mask,name:string,enabled:boolean,opacity:number,color:string,rgb:string|null,mode:string}
export type Meta={id:string,name:string,rev:number,w:number,h:number,raw:boolean,info:Record<string,any>}
export type State={warp?:import('./Warp').Warp,look?:{asset:string,name:string,strength:number},tone:Record<string,number>,mask:Mask,points:Point[],layers:Layer[],panel:string,master:string,dt:any[],protection:any,custom:any}
export type Doc={panelRev:number,panelText:string,schema:string,scenes:import('./InteractiveCanvas').Scene[],visual:string,meta:Meta,head:number,rev:number,paused:boolean,undo:boolean,redo:boolean,state:State,ui:any[]}
export type Act=(op:string,title:string,extra?:Record<string,unknown>)=>Promise<void>
export async function api(path:string,body?:any,binary=false,signal?:AbortSignal):Promise<any>{
 const form=body instanceof FormData
 const r=await fetch('/api/'+path,{method:body?'POST':'GET',headers:{'x-pc':'1',...(!form&&body?{'Content-Type':'application/json'}:{})},body:body?(form?body:JSON.stringify(body)):undefined,signal})
 if(!r.ok){const e=await r.json().catch(()=>({}));throw Error(e.error||e.detail||'本地服务暂不可用')}
 return binary?r.blob():r.json()
}
export function hasMask(m:Mask){return !!m.asset||m.strokes.length>0||m.invert}
export const tools=['调色','蒙版','修形','图层','暗房','历史'] as const
export type Tool=typeof tools[number]
export const toneLabels:Record<string,string>={ev:'曝光',contrast:'对比度',highlights:'高光',shadows:'阴影',sat:'饱和度',temp:'色温',tint:'色调',fade:'褪色',vignette:'暗角',localEV:'局部曝光',localSat:'局部饱和度'}
export const presets=[
 ['原图',{}],['山岚',{ev:.15,sat:-18,temp:-16,shadows:19,fade:16}],['琥珀',{temp:28,sat:8,contrast:9,highlights:-15,fade:7}],
 ['银盐',{contrast:22,sat:-100,fade:7,vignette:22}],['青屿',{temp:-24,tint:-8,highlights:-22,contrast:17}],['柔光',{ev:.18,contrast:-15,shadows:14,tint:8,fade:12}]] as const
export const neutral=Object.fromEntries(Object.keys(toneLabels).map(k=>[k,0]))
