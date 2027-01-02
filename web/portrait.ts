import {lang,tr} from './i18n'
import catalog from '../app/portrait_controls.json'

export const categories=catalog.categories
export type Category=keyof typeof categories
export type Side='both'|'left'|'right'
export type Choice={group:string,label:string,value:number,side:Side,direction:string}
export type Feature={id:string,label:string,ends?:string[],paired?:boolean,legacy?:string}
export const fields:Record<string,Feature&{group:string,body:boolean,single:boolean}>={}
type Row={name:string,items:Feature[],multi:boolean}
type Section={rows?:Row[],details?:Feature[],detailGroup?:string}
export const sections:Record<Category,Record<string,Section>>={face:{},mouth:{},skin:{},body:{}}
export const legacy:Record<string,string>={}

// Only presentation metadata is shared. The agent's guide stays on the server.
for(const group of catalog.groups){
 const pages=sections[group.category as Category]
 const section:Section=pages[group.page]??={}
 const items:Feature[]=group.items
 if(group.mode==='detail'){
   section.details=items
   section.detailGroup=group.name
 }else{
   const rows=section.rows??=[]
   rows.push({name:group.name,items,multi:group.mode==='multi'})
 }
 for(const item of items){
   fields[item.id]={...item,body:group.category==='body',single:group.mode==='single',
     group:categories[group.category as Category]+' · '+group.name}
   if(item.legacy)legacy[item.legacy]=item.label
 }
}
export function axisChoice({id,value,side}:{id:string,value:number,side:Side}):Choice{
 const {group,label,ends}=fields[id]
 return {group,label,side,value,direction:ends?.[value<0?0:1]??'增强'}
}
export function firstPreset([c]:Choice[]){
 if(!c)return ''
 return Object.keys(legacy).find(k=>legacy[k]===c.label) || c.group+' · '+c.label
}
export const skinTile:Record<string,number>={原生感:12,少女肌:13,奶油肌:14,婴儿肌:15,磨砂皮:12,素颜肌:0,身体嫩肤:1,水光肌:2,哑光肌:3,腮红肌:4,美黑肌:9,粉白:5,冷白:6,暖白:7,小麦色:8,美黑:9}

const en:Record<string,string>={
 修脸:'Face',脸型:'Shapes',美体:'Body',美肤:'Skin',比例:'Ratios',面部:'Contour',眼睛:'Eyes',鼻子:'Nose',眉毛:'Brows',原图:'Original',
 经典:'Classic',幼态:'Youthful',少年感:'Boyish',淡颜:'Soft',英气:'Bold',轮廓微调:'Fine tune',上庭:'Upper third',颅顶:'Crown',中庭:'Middle third',下庭:'Lower third',眼间距:'Eye spacing',
 小头:'Smaller head',瘦脸:'Slim face',头包脸:'Frame face',小脸:'Smaller face',窄脸:'Narrow face',流畅脸:'Smooth contour',黄金侧颜:'Profile',太阳穴:'Temples',面部对称:'Symmetry',颧骨:'Cheekbones',下颌线:'Jaw definition',祛双下巴:'Double chin',下颌:'Jaw',V脸:'V shape',下巴长短:'Chin length',尖下巴:'Chin point',发际线:'Hairline',上下:'Vertical',左右:'Horizontal',旋转:'Rotation',
 大小:'Size',眼高:'Height',眼宽:'Width',位置:'Position',眼距:'Spacing',倾斜:'Tilt',眼睑下至:'Lower lid',瞳孔大小:'Pupil size',内眼角:'Inner corner',外眼角:'Outer corner',
 '3D隆鼻':'3D nose',仿生鼻:'Natural',小翘鼻:'Upturned',驼峰鼻:'Aquiline',鼻翼:'Nostrils',鼻梁:'Bridge',提升:'Lift',鼻尖:'Tip',山根:'Root',
 立体眉型:'Brow shape',欧式眉:'Arched',柳叶眉:'Curved',标准眉:'Classic',剑眉:'Angled',粗细:'Thickness',眉峰:'Arch',间距:'Spacing',长短:'Length',
 '3D丰唇':'3D lips',花瓣唇:'Petal',嘟嘟唇:'Pout',欧美唇:'Full',唇形微调:'Fine tune',立体唇:'Definition',宽度:'Width',笑容管理:'Expression',微笑:'Smile lift',M唇:'Cupid’s bow',丰上唇:'Upper lip',丰下唇:'Lower lip',
 肤质:'Texture',肤色:'Tone',祛瑕:'Retouch',祛纹:'Lines',面部丰盈:'Volume',面部提拉:'Lift',质感:'Finish',原生感:'Natural',少女肌:'Fresh',奶油肌:'Cream',婴儿肌:'Soft',磨砂皮:'Velvet',
 AI肤质:'Skin looks',素颜肌:'Bare',身体嫩肤:'Body glow',水光肌:'Dewy',哑光肌:'Matte',腮红肌:'Rosy',美黑肌:'Bronze',磨皮:'Smooth',皮肤纹理:'Detail',祛油光:'Reduce shine',
 粉白:'Rose',冷白:'Cool',暖白:'Warm',小麦色:'Honey',美黑:'Tan',肤色统一:'Even skin tone',祛法令纹:'Smile lines',祛斑祛痘:'Blemishes',美白:'Brighten',祛黑眼圈:'Dark circles',亮眼:'Brighten eyes',白牙:'Whiten teeth',
 一键祛纹:'All lines',法令纹:'Smile lines',颈纹:'Neck',眼纹:'Eyes',唇纹:'Lips',抬头纹:'Forehead',一键丰盈:'Full face',面中:'Midface',眼周:'Eye area',额头:'Forehead',嘴角:'Lip corners',下巴:'Chin',鼻侧:'Nose sides',一键提拉:'Full face',轮廓:'Outline',口周:'Mouth area',
 一键身材:'Looks',局部:'Areas',自然:'Natural',纤细:'Slim',沙漏:'Hourglass',体态管理:'Posture',增肌塑形:'Define',减脂瘦身:'Lean',黄金比例:'Golden ratio',头肩比:'Head / shoulders',身腿比:'Leg ratio',腰臀比:'Waist / hip',
 瘦身:'Slim body',瘦腿:'Slim legs',长腿:'Long legs',丰胸:'Bust',天鹅颈:'Neck',瘦腰:'Waist',瘦手臂:'Arms',美胯:'Hips',宽肩:'Widen',直角肩:'Square',
 双侧:'Both',画面左:'Left',画面右:'Right',强度:'Intensity',微调:'Fine tune',可多选:'Multiple',
 缩小:'Smaller',放大:'Larger',收窄:'Narrower',加宽:'Wider',缩短:'Shorter',拉长:'Longer',下移:'Down',上移:'Up',逆时针:'CCW',顺时针:'CW',靠近:'Closer',分开:'Apart',降低:'Lower',抬高:'Raise',
 外扩:'Wider',内收:'Slimmer',向内:'In',向外:'Out',圆润:'Round',变尖:'Pointed',左移:'Left',右移:'Right',眼尾下垂:'Tilt down',眼尾上扬:'Tilt up',上提:'Raise',收拢:'Close',打开:'Open',变细:'Thin',加粗:'Thick',
 眉尾下垂:'Tilt down',眉尾上扬:'Tilt up',减弱笑意:'Less smile',增加笑意:'More smile',柔化唇峰:'Soften',突出唇峰:'Define',变薄:'Thinner',增厚:'Fuller'
}
export function pt(s:string){return lang==='en'&&Object.hasOwn(en,s)?en[s]:tr(s)}
export const sides={both:'双侧',left:'画面左',right:'画面右'}
export function shortLabel(c:Choice){
 const [area,section]=c.group.split(' · ')
 const scope=['大小','位置','倾斜','宽度','间距','长短','粗细'].includes(c.label)?pt(section==='微调'?area:section||area):''
 return [c.side==='both'?'':pt(sides[c.side]),scope,pt(c.label)].filter(Boolean).join(' ')
}
export function describe(c:Choice){
 return [c.group.split(' · ').map(pt).join(' · '),c.side==='both'?'':pt(sides[c.side]),pt(c.label),c.direction==='增强'?'':pt(c.direction),Math.abs(c.value)].filter(Boolean).join(' ')
}
