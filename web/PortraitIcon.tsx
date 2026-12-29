/// <reference types="vite/client" />
import type {ReactNode} from 'react'

// Local packs are optional. Build the lookup once, without depending on the
// desktop application's installation path or sending any request to it.
const files=import.meta.glob<string>('./portrait-local/*/*.png',{eager:true,query:'?url&no-inline',import:'default'})
const equivalents:Record<string,string>={
 '脸型/收拢下颌':'面部/下颌','脸型/调整下巴':'面部/下巴长短',
 '脸型/收窄面颊':'面部/窄脸','脸型/柔和轮廓':'面部/流畅脸',
 '嘴型/上扬嘴角':'嘴型/微笑','嘴型/饱满唇形':'嘴型/立体唇','嘴型/收窄唇宽':'嘴型/宽度'
}
export function PortraitIcon({group,label,children}:{group:string,label:string,children:ReactNode}){
 const key=group+'/'+label
 const src=files['./portrait-local/'+(equivalents[key]??key)+'.png']
 return src?<img className="portraitGlyph portraitLocal" alt="" draggable={false} src={src}/>:children
}
