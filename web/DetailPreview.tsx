import {Drawing,PortraitGlyph} from './PortraitGlyph'

// Each control shows its own landmark. The surrounding anatomy is a quieter line.
const oval='M9.5 17.5C9.5 9.8 13 6 20 6s10.5 3.8 10.5 11.5C30.5 27 23.8 34 20 34S9.5 27 9.5 17.5Z'
const cheek='M10 20q1 5 5 6m15-6q-1 5-5 6'
const jaw='M10.5 23Q14 32 20 33t9.5-10'
const side='M16 6C14.2 13 8.6 14 10 22q1 5 2.4 9.5m8-24Q27 7 27 16l3.5 5-3 .8-1.6 6.8-6-.6v5'
const forehead='M14 14q6-3 12 0'
const chin='M14 29q6 7 12 0'
const folds='M14.8 20.5q-3.1 1.8-2.3 5.5M25.2 20.5q3.1 1.8 2.3 5.5'
const smileLines:Drawing=['M12 18q-6 3-4 10M28 18q6 3 4 10','M17 9l-2 5q5 2 10 0l-2-5M14 24q6 2 12 0m-8 4h4']
const nose='M16.5 18 15 21q5 2 10 0l-1.5-3'
const twinkle='M28 5q.6 5.5 5.6 6-5 .5-5.6 6-.6-5.5-5.6-6 5-.5 5.6-6Z'
const leftRight='M5 18l2 2-2 2m30-4-2 2 2 2'
const lift='M6 25 5 15l-2 3m2-3 3 2m26 8 1-10 2 3m-2-3-3 2'
const wide='M8 10h24M8 8v4m24-4v4'
const vertical='M20 5v6m-3-3 3-3 3 3m-3 21v6m-3-3 3 3 3-3'
const gap='M15 16v7m10-7v7m-10-3.5h10'

const eye='M6 20Q19 5.8 34 20 20 34 6 20Z'
const iris='M14 15.3a6.3 6.3 0 1 0 12 0'
const pupil='M20 17a3 3 0 1 0 0 6 3 3 0 1 0 0-6Z'
const underEye='M10 27q10 7 20 0'
const eyes:Record<string,Drawing>={
 大小:[eye,iris,pupil],
 眼高:[eye,vertical,pupil],
 眼宽:[eye,wide,pupil],
 位置:[eye,'M5 29h30M30 10V5l-3 3m3-3 3 3',pupil],
 眼距:[gap,'M4 18q3-3 7 0m18 0q4-3 7 0M4 22q3 2 7 0m18 0q4 2 7 0'],
 倾斜:['M6 24Q16 7 34 16 23 32 6 24Z','M8 30 35 22',pupil],
 眼睑下至:[underEye,eye,pupil],
 瞳孔大小:[iris,eye,pupil],
 内眼角:['M13 14.8Q9 16 6 20l6.5 4.7',eye+iris,pupil],
 外眼角:['M27 15q4 1 7 5l-6 4.7M34 20l2-5',eye+iris,pupil]
}
const ridge='M14.5 8Q17 13 13 20M25.5 8Q23 13 27 20'
const base='M11 22c-4 4-1 7 3 6q6 5 12 0c4 1 7-2 3-6'
const noseDetails:Record<string,Drawing>={
 大小:[ridge+base,'M16.5 26q3.5 2.8 7 0'],
 鼻翼:['M11 22c-4 4-1 7 3 6m12 0c4 1 7-2 3-6',ridge+'M14 28q6 5 12 0'],
 鼻梁:[ridge,base],
 提升:['M20 8v12m-4-8 4-4 4 4',base],
 鼻尖:['M15.5 25q4.5 5 9 0',ridge+base],
 山根:['M14.5 8q5.5 3 11 0M15.5 11v4m9-4v4',base]
}
const brow='M6 19q13-4 19-3 4 1 9 6'
const brows:Record<string,Drawing>={
 粗细:[brow+'M6 23q10-3 18-3'],
 位置:[brow,vertical],
 倾斜:['M6 25 26 14l8 2','M7 29h26'],
 眉峰:['M6 23 24 14l10 8','M21 10l3-3 3 3'],
 间距:[gap,'M4 14q3-2 8 0m16 0q5-2 8 0'],
 长短:[brow,wide]
}

const upper='M6 20c5.6-1.8 8.4-10 14-5.3 5.6-4.7 8.4 3.5 14 5.3'
const lower='M6 20q14 16 28 0'
const seam='M6 20c6.6 1.4 10-1.6 14 0 4-1.6 7.4 1.4 14 0'
const outline=upper+lower
const mouth:Record<string,Drawing>={
 立体唇:[outline,seam+'M17 24q3 1.2 6 0'],
 大小:[outline,seam],
 宽度:[outline,wide],
 位置:[outline,vertical],
 笑容管理:['M5 18q15 12 30 0M5 15v5m30-5v5',lower],
 倾斜:['M6 22Q17 9 20 14q5-5 14 3-10 17-28 5Z','M7 22 33 17'],
 微笑:['M6 16q14 17 28 0','M5 14l3-1m27 1-3-1'],
 M唇:[upper,lower],
 丰上唇:[upper+seam,lower],
 丰下唇:[lower+seam,upper]
}

const marks:Record<string,Drawing>={
 上庭:[forehead,oval],颅顶:['M11 9q9-9 18 0',oval],中庭:['M12 19h16',oval],下庭:[chin,oval],眼间距:eyes.眼距,
 小头:['M5 6l4 4H5m4 0V6M35 6l-4 4h4m-4 0V6',oval],瘦脸:[leftRight,oval],
 头包脸:['M7 20C5-2 35-2 33 20',oval],小脸:[leftRight+chin,oval],窄脸:['M6 13v14m28-14v14',oval],
 流畅脸:[jaw,oval],黄金侧颜:[side],太阳穴:['M9.5 13v5M30.5 13v5',oval],面部对称:['M20 5v30',oval],
 颧骨:[cheek,oval],下颌线:[jaw,oval],祛双下巴:['M14 32q6 7 12 0',oval],
 下颌:['M10 21q.5 4.5 4.5 9M30 21q-.5 4.5-4.5 9',oval],V脸:['M12 26l8 8 8-8',oval],
 下巴长短:['M20 24v7m-3-3 3 3 3-3',oval],尖下巴:['M15 31l5 3 5-3',oval],
 发际线:['M10 15q10-9 20 0',oval],上下:[vertical,oval],左右:['M6 20h28M9 17l-3 3 3 3m22-6 3 3-3 3',oval],
 旋转:['M5 22Q3 8 17 4l-4-1m4 1-2 4',oval],
 一键丰盈:[forehead+cheek,oval],一键提拉:[lift,oval],轮廓:[jaw,oval],眼周:eyes.眼睑下至,面中:[cheek,oval],
 额头:[forehead,oval],法令纹:smileLines,嘴角:mouth.笑容管理,下巴:[chin,oval],鼻侧:noseDetails.鼻翼,口周:mouth.大小,
 祛法令纹:smileLines,祛斑祛痘:['M12 19h.5m3 2h.5m-3 2h.5m13-4h.5m-3 2h.5',oval],
 美白:[twinkle,oval],祛黑眼圈:eyes.眼睑下至,亮眼:[eye,iris,pupil],
 白牙:['M9 11C10 4 18 9 20 9s10-5 11 2c.8 5-1 7-2 13q-4 17-6.5 3c-.8-5-4.2-5-5 0Q15 41 11 24C10 18 8 16 9 11Z','M15 13q3 2 6 1'],
 一键祛纹:[forehead+folds,oval],颈纹:['M13 24q7 3 14 0M13 28q7 3 14 0','M10 7q10 13 20 0M14 11q2 17-7 21M26 11q-2 17 7 21'],
 眼纹:['M28 14l4-3m-2 7 5-1m-6 5 4 2','M5 20q10-10 21 0Q16 30 5 20Z'],
 唇纹:[seam,outline],抬头纹:['M14 12h12M13 16h14',oval],
 磨皮:[twinkle+cheek,oval],皮肤纹理:['M12 18l4 4m-4 0 2 2m14-6-4 4m4 0-2 2',oval],
 祛油光:[forehead+nose,oval],肤色统一:[cheek+chin,oval]
}
const features:Record<string,Record<string,Drawing>>={眼睛:eyes,眉毛:brows,鼻子:noseDetails,嘴型:mouth}

export function DetailPreview({group,label}:{group:string,label:string}){
 return <PortraitGlyph art={features[group]?.[label]??marks[label]}/>
}
