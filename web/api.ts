export type Point={x:number,y:number,dx:number,dy:number,r:number,name:string}
export type Stroke={kind:'brush'|'polygon'|'path',radius:number,mode:'add'|'subtract',points:[number,number][],path?:string,opacity?:number}
export type Mask={label:string,asset:string|null,feather:number,invert:boolean,strokes:Stroke[]}
export type Layer={mask:Mask,name:string,enabled:boolean,opacity:number,color:string,rgb:string|null,mode:string,heal?:boolean,}
export type Meta={id:string,name:string,rev:number,w:number,h:number,raw:boolean,info:Record<string,any>,closed?:boolean}
export type ColorStatus={engine:string,working:string,scene:boolean,hasScene:boolean,assigned?:string|null,input:string,inputModel?:'RGB'|'CMYK'|'GRAY'|'OTHER'|'RAW'|null,bits?:number,tagged?:boolean,wide:boolean,managedLayers?:boolean,compatibility:string[]}
export type State={develop:Record<string,any>,rt:{recipe:string,wide?:string,version:string,profile:string,pending?:boolean},warp?:import('./Warp').Warp,axes?:import('./PortraitAxes').AxisValue[],look?:{asset:string,name:string,strength:number,afterCustom?:boolean}|null,tone:Record<string,number>,mask:Mask,points:Point[],layers:Layer[],panel:string,master:string,protection:any,custom:any}
export type PanelReview={status:'ok'|'warning'|'incomplete',frames:number,flags:string[][],suggestAfter:boolean}
export type Doc={nativePreview?:boolean,rtPreview:boolean,rtDraftEdge?:number,rtError?:string,color?:ColorStatus,panelReview?:PanelReview|null,panelSuggestAfter?:boolean,controlLabels?:Record<string,{label?:string,unit?:string}>,panelRev:number,panelText:string,schema:string,scenes:import('./InteractiveCanvas').Scene[],visual:string,meta:Meta,head:number,rev:number,paused:boolean,undo:boolean,redo:boolean,state:State,ui:any[]}
export type Act=(op:string,title:string,extra?:Record<string,unknown>)=>Promise<void>
function readPanelKey(){
 const panel=new URLSearchParams(location.hash.slice(1)).get('pc')
 return panel===null?'':/^[\w-]{32}$/.test(panel)?panel:'invalid'
}
export let panelKey=readPanelKey()
// The host can reuse a localhost tab by changing only its URL fragment.
window.addEventListener('hashchange',()=>{
 const key=readPanelKey()
 if(key===panelKey)return
 panelKey=key
 window.dispatchEvent(new Event('pc-panel'))
})
export async function request(path:string,body?:any,signal?:AbortSignal){
 const form=body instanceof FormData
 const headers:Record<string,string>={'x-pc':'1'}
 if(panelKey&&path.startsWith('bridge/'))headers['x-pc-panel']=panelKey
 if(!form&&body)headers['Content-Type']='application/json'
 const r=await fetch('/api/'+path,{method:body?'POST':'GET',headers,body:body?(form?body:JSON.stringify(body)):undefined,signal})
 if(!r.ok){
  const e=await r.json().catch(()=>({}))
  const detail=Array.isArray(e.detail)?e.detail[0]?.msg?.replace(/^Value error, /,''):e.detail
  throw Error(e.error||detail||'本地服务暂不可用')
 }
 return r
}
export async function api(path:string,body?:any,binary=false,signal?:AbortSignal):Promise<any>{
 const r=await request(path,body,signal)
 return binary?r.blob():r.json()
}
export function hasMask(m:Mask){return !!m.asset||m.strokes.length>0||m.invert}
export const tools=['智能面板','调色','蒙版','修形','图层','暗房','历史','系统提示词'] as const
export type Tool=typeof tools[number]
export const toneLabels:Record<string,string>={localEV:'局部曝光',localSat:'局部饱和度'}
