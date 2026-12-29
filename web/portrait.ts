import {lang,tr} from './i18n'

export const categories={face:'修脸',mouth:'嘴型',skin:'美肤',body:'美体'}
export type Category=keyof typeof categories
export type Side='both'|'left'|'right'
export type Choice={group:string,label:string,value:number,side:Side,direction:string}
export const legacy:Record<string,string>={jaw:'收拢下颌',chin:'调整下巴',cheeks:'收窄面颊',soft:'柔和轮廓',lips:'饱满唇形',smile:'上扬嘴角',mouth:'收窄唇宽',waist:'收拢腰线',shoulders:'舒展肩线'}
export function firstPreset([c]:Choice[]){
 if(!c)return ''
 return Object.keys(legacy).find(k=>legacy[k]===c.label) || c.group+' · '+c.label
}

// A direction pair defines the negative and positive ends of a signed slider.
export type Directions=[string,string]
type Detail={label:string,ends?:Directions,paired?:boolean}
type Row={name:string,items:string[],multi?:boolean}
type Section={rows?:Row[],details?:Detail[]}
const row=(name:string,items:string,multi=false):Row=>({name,items:items.split(' '),multi})
const detail=(label:string,ends?:Directions,paired=false):Detail=>({label,ends,paired})
const skin=(items:string):Section=>({details:items.split(' ').map(label=>detail(label))})
const size:Directions=['缩小','放大'],width:Directions=['收窄','加宽'],height:Directions=['缩短','拉长']
const lift:Directions=['下移','上移'],angle:Directions=['逆时针','顺时针'],distance:Directions=['靠近','分开']
export const sections:Record<Category,Record<string,Section>>={
 face:{
  脸型:{rows:[row('脸型','经典 幼态 少年感 淡颜 英气'),row('轮廓微调','收拢下颌 调整下巴 收窄面颊 柔和轮廓',true)]},
  比例:{details:[detail('上庭',height),detail('颅顶',['降低','抬高']),detail('中庭',height),detail('下庭',height),detail('眼间距',distance)]},
  面部:{details:[
   detail('小头'),detail('瘦脸',['外扩','内收'],true),detail('头包脸'),detail('小脸'),detail('窄脸',['加宽','收窄'],true),
   detail('流畅脸'),detail('黄金侧颜'),detail('太阳穴',['向内','向外'],true),detail('面部对称'),detail('颧骨',width,true),
   detail('下颌线'),detail('祛双下巴'),detail('下颌',width,true),detail('V脸',undefined,true),detail('下巴长短',height),
   detail('尖下巴',['圆润','变尖'],true),detail('发际线',lift),detail('上下',lift),detail('左右',['左移','右移']),detail('旋转',angle)
  ]},
  眼睛:{details:[
   detail('大小',size,true),detail('眼高',height,true),detail('眼宽',width,true),detail('位置',lift,true),detail('眼距',distance,true),
   detail('倾斜',['眼尾下垂','眼尾上扬'],true),detail('眼睑下至',['上提','下移'],true),detail('瞳孔大小',size,true),
   detail('内眼角',['收拢','打开'],true),detail('外眼角',['收拢','打开'],true)
  ]},
  鼻子:{rows:[row('3D隆鼻','仿生鼻 小翘鼻 驼峰鼻')],details:[
   detail('大小',size),detail('鼻翼',width,true),detail('鼻梁',width),detail('提升',lift),detail('鼻尖',size),detail('山根',['降低','抬高'])
  ]},
  眉毛:{rows:[row('立体眉型','欧式眉 柳叶眉 标准眉 剑眉')],details:[
   detail('粗细',['变细','加粗'],true),detail('位置',lift,true),detail('倾斜',['眉尾下垂','眉尾上扬'],true),
   detail('眉峰',['降低','抬高'],true),detail('间距',distance,true),detail('长短',height,true)
  ]}
 },
 mouth:{嘴型:{rows:[row('3D丰唇','花瓣唇 嘟嘟唇 欧美唇'),row('唇形微调','上扬嘴角 饱满唇形 收窄唇宽',true)],details:[
   detail('立体唇'),detail('大小',size),detail('宽度',width),detail('位置',lift),detail('笑容管理',['减弱笑意','增加笑意']),
   detail('倾斜',angle),detail('微笑'),detail('M唇',['柔化唇峰','突出唇峰']),detail('丰上唇',['变薄','增厚']),detail('丰下唇',['变薄','增厚'])
 ]}},
 skin:{
  肤质:{rows:[row('质感','原生感 少女肌 奶油肌 婴儿肌 磨砂皮'),row('AI肤质','素颜肌 身体嫩肤 水光肌 哑光肌 腮红肌 美黑肌')],...skin('磨皮 皮肤纹理 祛油光')},
  肤色:{rows:[row('肤色','粉白 冷白 暖白 小麦色 美黑')],...skin('肤色统一')},
  祛瑕:skin('祛法令纹 祛斑祛痘 美白 祛黑眼圈 亮眼 白牙'),
  祛纹:skin('一键祛纹 法令纹 颈纹 眼纹 唇纹 抬头纹'),
  面部丰盈:skin('一键丰盈 面中 眼周 法令纹 额头 嘴角 下巴 鼻侧'),
  面部提拉:skin('一键提拉 眼周 面中 额头 轮廓 口周')
 },
 body:{
  一键身材:{rows:[row('一键身材','经典 自然 纤细 沙漏 体态管理 增肌塑形 减脂瘦身')]},
  比例:{rows:[row('比例','黄金比例 头肩比 身腿比 腰臀比',true)]},
  局部:{rows:[row('局部','瘦身 瘦腿 长腿 丰胸 天鹅颈 瘦腰 瘦手臂 美胯 宽肩 直角肩 收拢腰线 舒展肩线',true)]}
 }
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
