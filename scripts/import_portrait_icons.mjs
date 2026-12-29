// Optional local artwork. Read only named panel icons from an installed copy.
// Usage: node scripts/import_portrait_icons.mjs <path to resources/vimo>
import {copyFileSync,existsSync,mkdirSync,readFileSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {fileURLToPath} from 'node:url'

if(!process.argv[2])throw Error('Specify the installed resources/vimo folder')
const root=resolve(process.argv[2])
const out=fileURLToPath(new URL('../web/portrait-local/',import.meta.url))
const panels=JSON.parse(readFileSync(join(root,'panels_data.json'),'utf8')).win
const groups={
 'face-reshape':{脸型:'脸型',比例:'比例',面部:'面部','3d塑颜':'面部',眼睛:'眼睛',鼻子:'鼻子',眉毛:'眉毛',嘴巴:'嘴型'},
 'body_beauty':{一键身材:'美体',比例:'美体',局部:'美体'},
 'pc-beauty-face':{祛皱:'祛纹',面部丰盈:'面部丰盈'}
}
const aliases={妈生鼻:'仿生鼻',m唇:'M唇'}
let count=0
for(const [panel,categories] of Object.entries(groups)){
 for(const category of panels[panel]?.category_list??[]){
  if(!Object.hasOwn(categories,category.category_name))continue
  const folder=join(out,categories[category.category_name])
  for(const effect of category.effect_item_list){
   for(const item of effect.children?.length?effect.children:[effect]){
    const name=item.effect_name
    if(!/^[\p{Script=Han}A-Za-z0-9]{1,24}$/u.test(name)||!/^\d+$/.test(item.uuid))continue
    if(['左眼旋转','右眼旋转','眼尾上扬'].includes(name))continue
    const source=join(root,'icons',item.uuid+'.png')
    if(!existsSync(source))continue
    mkdirSync(folder,{recursive:true})
    copyFileSync(source,join(folder,(aliases[name]??name)+'.png'))
    count++
   }
  }
 }
}
if(!count)throw Error('No matching portrait icons')
console.log('Imported '+count+' local portrait icons. Rebuild the web app to use them.')
