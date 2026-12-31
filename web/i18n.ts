export type Language='zh'|'en'
const saved=localStorage.getItem('forge.language')
export let lang:Language=saved==='en'||saved==='zh'?saved:navigator.language.startsWith('zh')?'zh':'en'
export function setLanguage(next:Language){
  lang=next
  document.documentElement.lang=lang==='zh'?'zh-CN':'en'
  localStorage.setItem('forge.language',lang)
}
document.documentElement.lang=lang==='zh'?'zh-CN':'en'
const en:Record<string,string>={
'系统提示词':'System prompts','提示词':'Prompts',
'请先建立选区':'Make a selection first.','请检查导出参数':'Check your export options.','请输入有效的文件名，不含路径或结尾空格':'Enter a filename without paths or trailing spaces.',
'超出 PSD 尺寸或图层限制':'PSD size or layer limit exceeded.','PSD 超过 2 GB，请缩小尺寸、改用 8 位或合并图层':'PSD exceeds 2 GB. Reduce size, use 8-bit or flatten layers.',
'导出尺寸过大，请缩小尺寸':'Reduce the output dimensions.','导出目录不可用':'The export directory is unavailable.','同名文件过多，请修改文件名':'Too many duplicates. Choose another filename.',
'查看已收起':'View hidden photos',
'图库管理':'Manage library','底部胶卷':'Filmstrip','磁盘占用':'Storage','取消':'Cancel','多选':'Select','清空胶卷':'Clear filmstrip',
'全选本页':'Select page','取消本页':'Deselect page','移除所选':'Remove','恢复所选':'Restore','从图库移除':'Remove from library','从胶卷移除':'Remove from filmstrip',
'已移除':'Removed','已恢复':'Restored','胶卷范围':'Filmstrip filter','当前胶卷':'On filmstrip','已收起':'Hidden','没有收起的照片':'No hidden photos.',
'胶卷为空。可从「已收起」恢复照片。':'The filmstrip is empty. Select Hidden to restore photos.',
'点击照片即可恢复到胶卷并打开。':'Click a photo to restore and open it.',
'仅移除目录索引。硬盘原片、胶卷和修图记录都会保留，重新索引目录即可找回。':'Only the folder index will change. Originals, the filmstrip and edit history stay intact. Reindex the folder to restore these entries.',
'照片将收起到「已收起」，可随时恢复。硬盘原片、修图记录和导出文件都会保留。':'Restore these photos anytime from Hidden. Originals, edit history and exports stay intact.',
'修图素材':'Editing assets','导入的原片副本':'Imported copies','已导出文件':'Exports','缓存':'Cache','其他工程文件':'Other project files',
'当前工程占用':'Project size','刷新占用':'Refresh storage','正在统计…':'Calculating…','所在磁盘可用':'Free on disk',
'仅统计当前工程目录，不含外部链接的原片。':'Only project files are counted. Linked originals outside the project are excluded.',
'已跳过链接或无法读取的项目':'Skipped links or inaccessible items','可清理':'Reclaimable','清理缓存':'Clear cache','已清理':'Cleared','个文件':'files','释放':'Freed',
'占用中或无法清理':'Busy or unavailable','缩略图、预览和分析缓存可按需重建。':'Thumbnails, previews and analysis data rebuild on demand.',
'仅清理可重新生成的缩略图、预览和分析缓存。原片、修图记录及导出文件都会保留。下次打开照片可能稍慢。':'Only regenerable thumbnails, previews and analysis data will be cleared. Originals, edit history and exports stay intact. Photos may open more slowly next time.',
'缓存目录不可用':'Cache folder unavailable','请确认清理缓存':'Confirm cache cleanup',
'排队中':'Queued','修图完成，点击查看':'Edit complete. Click to view.',
'选好后发送给 Codex':'Select, then send to Codex','补充要求（可选）':'Add details (optional)','取消选择':'Clear selection',
'已绑定当前对话':'Linked to this chat','已绑定指定对话':'Linked to a chat','正在连接':'Connecting','未绑定对话 · 仅排队':'No chat linked · Queue only',
'对话已断开，请重新打开面板':'Link lost. Reopen the panel.','无法投递到当前对话，请检查 Codex CLI 后重试':'Could not queue in this chat. Check the Codex CLI and retry.','照片已更新，请重新发送':'Photo changed. Send again.',
'无法启动 Codex，请检查登录和 CLI':'Check the Codex CLI and sign-in','未能唤醒对话，请重试':'Could not wake the chat. Retry.',
'Codex 未领取请求，请重试':'Request unclaimed. Retry.','等待 Codex 超时，请重试':'Codex timed out. Retry.',
'对话连接已失效，请在 Codex 中重新打开工作台':'Reopen the editor in your Codex chat.',
'这张照片已有修图请求，请等待完成或先取消':'An edit is pending for this photo. Wait or cancel it first.',
'蒙版缓存':'Mask cache','命中':'hits','蒙版图块':'Mask tiles',
'跟随 Codex':'Follow Codex','停止跟随 Codex':'Stop following Codex','试调预览':'Unsaved preview','任务进度':'Task progress',
'检查画面':'Inspect photo','定位关键点':'Detect landmarks','读取 RAW':'Read RAW','生成选区':'Select subject','精细抠图':'Refine matte','清空选区':'Clear selection','显影':'Develop','准备局部编辑':'Prepare local edit','本地算法':'Custom operation',
'待 Codex 领取':'Waiting for Codex','待领取':'Queued','处理中':'Running','已完成':'Done','未完成':'Failed','已取消':'Cancelled','已过期':'Outdated','面板设计':'Panel design',
'发给 Codex':'Ask Codex','继续调整':'Refine','生成智能面板':'Design panel with Codex','发送':'Send','请检查 Codex 登录':'Check Codex sign-in','重试':'Retry','隐藏回执':'Dismiss','取消请求':'Cancel request',
'说明':'Details','画布锚点':'On-image pins','由 Codex 设计':'Ask Codex','jaw':'Jaw','chin':'Chin','cheeks':'Cheeks','soft':'Soft outline','lips':'Lips','smile':'Smile','mouth':'Mouth','waist':'Waist','shoulders':'Shoulders',
'调色':'Color','蒙版':'Mask','修形':'Shape','图层':'Layers','暗房':'Develop','历史':'History','智能':'Smart','专业':'Pro','预设':'Looks',
'导入 LUT (.cube)':'Import LUT (.cube)','导入 LUT':'Import LUT','应用 LUT':'Apply LUT','LUT 强度':'LUT intensity','照片已更新，请从 LUT 库重新选择':'Photo updated. Select the LUT again from the library.',
'LUT 库':'LUT library','本地 LUT 库':'Local LUT library','导入文件夹':'Import folder','本地目录':'Local folder','复制目录':'Copy path','已复制 LUT 目录':'LUT folder path copied','请选中下方路径手动复制':'Select and copy the folder path manually.',
'打开目录':'Open folder','请复制 LUT 目录路径':'Copy the LUT folder path instead.','LUT 目录不可用':'LUT folder unavailable','LUT 名称已存在':'LUT name already in use.',
'整体调色':'Tone','整体调色顺序':'Global tone order','算法前':'Before effect','算法后':'After effect','试调检查':'Check','在小图上试调，不改变照片':'Test small previews without editing the photo',
'用 + 组合双轴，逗号分隔控件':'Use + to pair axes and commas to separate controls',
'建议将整体调色放在算法后，保留算法的输入颜色。':'Consider applying tone after the effect to preserve its input colors.','此算法依赖输入颜色或亮度，可先试调检查。':'This effect depends on input color or brightness. Try a preview check.','试调时出现疑似直边色块。':'Test adjustments revealed possible hard-edged patches.','试调检查未完成。':'Preview check incomplete.','小图试调未发现新增直边色块。':'No new hard-edged patches found in small previews.',
'单选直接应用，多选仅入库':'One file applies immediately. Multiple files only go into the library.','单选直接应用，多选或导入文件夹仅入库。换照片后可在这里复用。':'Import one file to apply it. Import multiple files or a folder to save them here for any photo.',
'新增':'Added','重复':'Duplicates','失败':'Failed','搜索 LUT':'Search LUTs','未找到匹配的 LUT':'No matching LUTs','LUT 名称':'LUT name','重命名':'Rename','保存名称':'Save name','移出 LUT 库':'Remove from LUT library','确认移出':'Remove',
'仅移出列表，保留文件和已应用的效果。':'Files and edits are kept. Only the library entry is removed.','请输入 1 到 96 个字符的 LUT 名称':'Enter a LUT name of 1 to 96 characters.','LUT 已移出库':'LUT already removed from the library.',
'LUT 超过 20 MiB':'LUT exceeds 20 MiB','请选择 .cube 文件':'Choose a .cube file','仅支持 2 到 65 阶 3D LUT':'Select a 3D LUT with a grid size of 2 to 65.','无效的立方体尺寸声明':'Invalid LUT size declaration.',
'仅支持标准 0~1 输入域':'Only the standard 0–1 input range is supported.','仅支持标准 .cube 3D LUT':'Only standard .cube 3D LUTs are supported.','LUT 数值异常':'Invalid LUT value.','LUT 行数和阶数不匹配':'LUT row count does not match its grid size.',
'曝光':'Exposure','对比度':'Contrast','高光':'Highlights','阴影':'Shadows','色温':'Temperature','色调':'Tint','饱和度':'Saturation','褪色':'Fade','暗角':'Vignette','局部曝光':'Local EV','局部饱和度':'Local saturation',
'明度分布':'Luminance','当前照片的明度分布':'Luminance histogram','影调预设':'Tone presets','原图':'Original','山岚':'Mist','琥珀':'Amber','银盐':'Silver','青屿':'Island','柔光':'Glow',
'照片已在另一端更新，未提交的预览已取消':'Photo updated elsewhere. Draft cleared.','智能面板已更新':'Panel updated','导入':'Import','正在导出':'Exporting','工作室':'Studio','离线':'Offline','已接管':'Paused','已保存 · V':'Saved · V','已连接':'Connected',
'撤销 (Ctrl Z)':'Undo (Ctrl Z)','重做 (Ctrl Shift Z)':'Redo (Ctrl Shift Z)','恢复 Agent 写入':'Resume agent writes','暂停 Agent 写入并接管':'Pause agent writes','恢复':'Resume','接管':'Pause','导入照片':'Import photos','导出':'Export','导出当前版本':'Export current version',
'分享用 · sRGB':'Web · sRGB','RGB 16 位':'16-bit RGB','16 位 · 嵌入 ICC':'16-bit · ICC','透明抠图':'Cutout','PNG · 当前选区':'PNG · Selection','灰度 PNG 16 位':'Grayscale PNG 16-bit','已保存':'Saved','下载副本':'Download copy','关闭提示':'Dismiss','打开照片开始编辑':'Open a photo','支持 JPEG、TIFF、PNG 与相机 RAW':'JPEG, TIFF, PNG and camera RAW','从本机导入':'Import from device',
'添加控制点':'Add pin','胶片模拟':'Film simulation','暖调负片':'Warm negative','冷调反转':'Cool slide','黑白银盐':'Silver B&W','移除 LUT':'Remove LUT','载入 .cube':'Load .cube','胶片强度':'Film strength','关闭差异':'Hide changes','方案差异':'Difference','对比原片':'Compare original','原尺寸观察':'Actual pixels','编辑蒙版':'Edit mask','编辑控制点':'Edit pins','还原影调':'Reset tone','智能面板':'Smart panel','基础调色':'Basic adjustments','重置影调':'Reset tone','影调':'Tone','色彩':'Color','质感':'Texture',
'选区与蒙版':'Selection & mask','笔':'strokes','显示选区':'Show selection','叠加':'Overlay','HQ-SAM 点选':'HQ-SAM points','加入点':'Include','排除点':'Exclude','平移':'Pan','撤点':'Undo point','生成选区 ·':'Select ·','人像分区':'Portrait regions','人物':'Person','头发':'Hair','脸部':'Face','服饰':'Clothes','皮肤':'Skin','配饰':'Details','手工修正':'Refine','补选':'Add','擦除':'Erase','画笔半径':'Brush radius','羽化':'Feather','反选':'Invert','优化边缘':'Refine','清空':'Clear','ViTMatte 精细抠图':'ViTMatte edges','局部调色':'Local color','解除保护':'Unlock','锁定选区内的像素':'Lock selected pixels','空白':'Empty','导向滤波':'Guided filter',
'局部修形':'Reshape','拖动形变':'Warp','人像预设':'Portrait','脸型':'Face','嘴型':'Mouth','体型':'Body','舒展肩线':'Open shoulders','收拢腰线':'Waist','上扬嘴角':'Smile','饱满唇形':'Fuller lips','收窄唇宽':'Lip width','收拢下颌':'Jawline','调整下巴':'Chin','收窄面颊':'Cheeks','柔和轮廓':'Soft contour','识别身体':'Find body','识别人脸':'Find faces','识别到':'Found','个人体':' bodies','张面孔':' faces','控制点 ·':'Pins ·','控制点':'pins','手动控制点':'Manual pin','影响半径':'Radius','水平位移':'Horizontal','垂直位移':'Vertical','删除当前点':'Delete pin','恢复原始形态':'Reset shape',
'局部修复':'Local repair',
'图层合成':'Layers','选取填充色':'Fill color','添加填充':'Add fill','导入补丁':'Add patch','建立选区':'Make selection','合成顺序':'Stack','删除图层':'Delete layer','混合模式':'Blend mode','正常':'Normal','滤色':'Screen','正片叠底':'Multiply','上移':'Move up','下移':'Move down','不透明度':'Opacity','显影底图':'Developed base','关闭差异图':'Hide changes','查看局部变化 ×4':'Changes ×4','颜色填充':'Color fill',
'darktable 显影':'darktable','重新显影':'Develop again','曝光模块':'Exposure','使用当前曝光重新显影':'Develop at this exposure','导出显影配方 XMP':'Export XMP','当前配方':'Recipe','显影模块':'Modules','默认':'Default','照片信息':'Photo info','图像尺寸':'Size','相机':'Camera','传感器宽度':'Sensor width','传感器高度':'Sensor height','黑电平':'Black level','白电平':'White level',
'版本历史':'History','手动':'Manual','原片':'Original','还原初始状态':'Restore original','打开本地图库':'Open library','图库':'Library','上一张':'Previous','下一张':'Next','图层 ·':'layers ·','· 已锁定':'· Locked',
'照片图库':'Photo library','本地图库':'Library','张':'photos','关闭图库':'Close library','照片目录':'Folders','全部目录':'All folders','搜索文件名':'Search files','没有找到匹配的照片':'No matching photos','还没有照片目录。可从本机导入，或用 pc.cmd index 登记照片目录。':'Import photos or add a folder with pc.cmd index.','导入本机文件':'Import from device','上一页':'Previous page','下一页':'Next page','正在打开':'Opening',
'正在读取照片…':'Loading photo…','正在处理':'Processing','更新预览':'Preview','拖动分界线':'Drag to compare','方案差异 ×6':'Difference ×6','原尺寸采样':'Original pixels','差异 ×4':'Difference ×4','缩小':'Zoom out','放大':'Zoom in','原尺寸局部':'Actual pixels','适应画布':'Fit','对比':'Compare',
'停用方案':'Disable plan','启用方案':'Enable plan','锚点 ·':'pins ·','位移场 ·':'fields ·','保护区':'locks','· 选区外':'· Outside','· 选区内':'· Inside','采用建议':'Apply suggestion','归零':'Zero','定位 ·':'Find ·','隐藏布点':'Hide pins','查看布点':'Show pins','编辑方案细节':'Plan detail','选择分项，微调锚点':'Fine-tune pins','选取锚点':'Select pin','锚点':'Pin','横向偏移':'Offset X','纵向偏移':'Offset Y','水平半径':'Radius X','垂直半径':'Radius Y','旋转角度':'Rotation','衰减指数':'Falloff',
'计算设备':'Compute','关闭设备信息':'Close devices','等待首次渲染':'Awaiting first render','像素引擎':'Pixel engine','尚未运行':'Idle','底图显存缓存':'GPU cache','尚未显影':'Idle','推理 · 首选':'Inference · Preferred','HQ-SAM 编码':'HQ-SAM encoder','HQ-SAM 解码':'HQ-SAM decoder','未加载':'Idle','读取中…':'Loading…',
'导入原片':'Import','切换版本':'Change version','调整参数':'Adjust','下颌与下巴的衔接':'Jawline & chin','画面左侧轮廓':'Left contour','画面右侧轮廓':'Right contour','下巴弧线':'Chin arc','左侧下颌角':'Left jaw','右侧下颌角':'Right jaw','左侧过渡':'Left transition','右侧过渡':'Right transition','选区曝光':'Mask exposure','选区饱和度':'Mask saturation','局部检查':'Inspect','修正人物分区':'Refine person','手动添加控制点':'Add a pin','恢复初始照片':'Restore original',
'本地服务暂不可用':'Local service unavailable','会话已失效，请刷新页面':'Session expired. Refresh the page.','已有更新，请重新读取工程':'Reload the latest version','版本已更新或已接管':'Updated or paused','版本已更新，请重新观察':'Version changed. Refresh and try again.','用户已接管或锁定':'Paused or locked'
}
export function tr(s:string):string{
 if(!s||lang==='zh')return s
 const key=s.trim()
 return Object.hasOwn(en,key)?s.replace(key,en[key]):s
}
