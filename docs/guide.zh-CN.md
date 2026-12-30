# Latent Forge 操作手册

本机照片工作台。浏览器、Codex 和 Python 脚本共享同一份编辑历史。工具可独立调用，面板可以随照片变化。

## 打开

在 Codex 桌面应用中修图时，代理选定照片后会在当前对话右侧打开工作台。后续预览、编辑和导出复用这个面板。若宿主不支持打开面板，代理会提供本机链接，服务不会自动弹出外部浏览器。

双击 [Start-PhotoCore.cmd](../Start-PhotoCore.cmd) 仅启动或复用本机服务。可以手动打开[本机工作台](http://127.0.0.1:7926/)，也可以用 `.\Start-PhotoCore.cmd --browser` 打开系统浏览器。服务仅监听本机回环地址。关闭网页会保留服务，导出结束后可以运行 `.\Stop-PhotoCore.ps1` 释放进程。

- 左下方「图库」用来筛选已登记目录，底部胶卷显示已打开照片。拖入文件或点击「导入」会保存一份工程内副本。CLI 链接的照片保留原位置。
- 点击工具栏的「智能面板」可直接打开当前照片的控件，也可以从「调色 → 智能」进入。切换面板不会发送新的修图请求。
- 点击「调色」打开「专业」，可调整曝光、对比度、色温和饱和度等参数。内置调色预设暂时隐藏，已有的胶片风格仍然保留。
- 「蒙版」支持 HQ-SAM 加入点和排除点、人物分区、补选、擦除、羽化、局部调色。红色是当前选区。「优化边缘」使用导向滤波。「ViTMatte 精细抠图」推断软边 Alpha。再次分区会保留手绘笔触，想完全重选可先清空。精修会把现有蒙版烘焙为新的灰度底图，旧笔触可在历史里找回。
- 「锁定选区内的像素」冻结当前合成结果。任何非零 Alpha 都视为受保护，锁定前请检查软边。用户可在同一位置解除保护。右上角「接管」会暂停当前照片的 Agent 写入。
- 「修形」顶部有人像预设。修脸、嘴型和美体使用轮廓示意图，美肤使用独立生成的样图。下方的「局部修形」仍可在照片上拖动创建控制点，各点的半径、方向、位移均可编辑。遮挡、背景直线和多人场景应放大核对。
- 「图层」提供选区填充、局部候选图、透明度、顺序和正常、滤色、正片叠底三种混合。导入补丁按钮接受等画布尺寸文件，小块回贴可用 SDK。
- RAW 通过 [darktable 5.8 MCP](https://github.com/darktable-org/darktable/blob/release-5.8.0/src/mcp/README.md) 显影。每次在私有目录内复制输入并建立临时数据库，输出 16 位 PPM。XMP 只包含 darktable 显影部分。更换显影栈会从源文件重建，几何尺寸变化会拒绝写入。
- 画布滚轮缩放，双击切换原尺寸和适应模式。1:1 按工程坐标读取全分辨率裁片。按反斜杠或「对比」拖动分界。Ctrl+Z 撤销，Ctrl+Shift+Z 重做。历史支持回到分支。非输入控件状态下方向键换片。

## 本地 LUT 库

打开照片，在「调色 → 专业」顶部点击「导入 LUT (.cube)」。支持标准 0–1 输入域的 2–65 阶 3D LUT，每个文件最大 20 MiB。

- **导入** 单选文件会存入库并立即应用。多选文件或在「LUT 库」里点「导入文件夹」，只会将所选文件或子目录中的 `.cube` 存入库，当前照片保持不变。相同调色数据只保留一项，同名但效果不同的 LUT 自动加序号。
- **复用** 换照片或重启后，打开同一工程的「LUT 库」，搜索并点击名称即可应用。拖动「LUT 强度」调整效果。另选一个会替换当前 LUT，点击当前名称旁的 × 只移除本张照片的 LUT，其他调色参数保持不变。
- **管理** 点击铅笔重命名，点击减号并确认可将 LUT 移出列表。两项操作都不改动原文件、工程副本或已保存的照片版本。再次导入可以恢复已移出的 LUT。
- **目录** 默认工程将副本保存在 `data/Studio.pcore/luts/`。可复制目录路径，在 Windows 上也可点「打开目录」。请从面板导入文件，直接复制到目录不会自动登记。清理缓存不会清空 LUT 库。

新导入的 LUT 在照片专属算法完成后、图层合成前生效。旧版本沿用保存时的处理顺序。

## 导出为

点击右上角「导出」，选择预设或直接调整参数。预览使用当前已保存的版本，最长边为 1200 像素。可以缩放、拖动检查。压缩文件的体积根据预览估算，实际导出从全分辨率渲染。关掉窗口不会写文件。

- **PSD** 可选 8 位或 16 位。勾选「保留图层」时，显影、调色、修形和自定义操作写入底图。填充和补丁导出为像素图层，保留图层顺序、名称、可见性、混合模式、不透明度及可编辑的像素蒙版。保护区单独置顶。没有叠加图层时，默认只有一张已调整的底图。
- **附带隐藏的原始底图** 默认关闭。开启后，PSD 包含一张隐藏的、未修饰的导入图像，其他人可以显示这一层。RAW 文件和工程历史仍保存在本机。PSD 使用未压缩通道，文件需小于 2 GB。过大时可缩小尺寸、改为 8 位或取消「保留图层」。
- **JPEG、WebP** 可调整品质。JPEG 支持渐进显示及色度采样，WebP 可切到无损。**PNG、TIFF** 可选 8 位或 16 位和无损压缩。先建立选区，再在 PNG 的「内容」中选择透明抠图或灰度蒙版。
- **尺寸与颜色** 宽高默认联动，可解锁、选择重新采样算法。分辨率只影响打印尺寸，不改变像素数量。RGB 输出使用 sRGB，可选择是否嵌入 ICC 配置文件。图像不附带原片 EXIF 和定位数据。
- **文件名** 只需填写名称，扩展名自动添加。文件保存在 `data/Studio.pcore/exports`，重名自动编号。勾选「同时下载副本」或点击完成提示可再保存一份。暗房中的 XMP 显影配方仍单独导出。

SDK 和 `pc_export` 可传入 `options`，例如 `s.export(doc, 'psd', head=head, options={'name':'精修', 'depth':16, 'layers':True, 'ppi':300})`。仅指定 `width` 或 `height` 时按原比例缩放。

## Codex 自主修形

在 Codex 右侧工作台确认输入框上方显示「已绑定当前对话」。在「修形」中选择人像预设，多人照片可以先识别人脸或身体并选定人物。可以只选预设，也可以补充文字，例如「保留原有下颌角」。点发送箭头后，当前对话会自动领取、看图并提交调整。再次点击选中的预设可以取消选择。面板图标单独请求布局。

卡片展示风格或作用区域。点击卡片后可调强度。「原图」仅清除同组风格，标有「可多选」的选项可以叠加。修脸、嘴型和美肤可一起发送。双向滑杆以零为中心，双击回到零。左右均以画面为准，选「双侧」后调值会覆盖该项的左右设置。切换到美体或从美体切回人脸会清除上一类选择，避免将人脸序号误作身体序号。发送前可逐项移除或点上方的已选数量清空。

**本机图标**　「修形」和类 MDX 面板共用一套图标。可以从本机安装的醒图专业版导入图标，在项目根目录运行以下命令，将路径换成本机的 `resources/vimo` 文件夹。

```powershell
node scripts/import_portrait_icons.mjs "C:\Apps\retouch-pro\resources\vimo"
npm --prefix web run build
```

刷新工作台后生效。导入器按分组和名称匹配图标，仅复制 PNG。没有匹配项时保留内置线稿或样图。`web/portrait-local/` 和构建产物 `web/dist/` 不进入 Git。含本机图标的构建产物仅供本机使用。

工作台通过本机 Codex CLI 给绑定对话发送一行通知，例如 `$latent-forge 领取并执行修图 #LF-0123456789ABCDEF`。请求号是完整 ID。非默认端口会附在通知末尾。照片、预设和补充说明保留在工作台，当前对话按号领取。

从照片目录等其他工作区使用时，在项目根目录运行一次 `.\scripts\install_skill.ps1`。脚本把 [Latent Forge 专用 Skill](../.agents/skills/latent-forge/SKILL.md) 链接到当前用户的 Codex 技能目录，随仓库更新，不覆盖同名安装。未注册 MCP 时，Skill 自带的助手通过本机 SDK 办理领取、预览、续租和提交。升级旧版时重新构建 WebUI、重启服务并在 Codex 中重新打开面板。

「待 Codex 领取」表示请求仍在排队。对话正忙时，可能要等当前回合结束。看到「处理中」才表示对话已领取。完成后，照片版本和回执一起更新。若在此期间修改照片、接管或取消，旧请求无法提交。投递失败或等待超时后可以重试。不会自动套用本地人像预设。发送可能消耗账号额度。

可以在多个 Codex 对话中同时修不同的照片，也可以在一个面板里切到另一张照片继续发送。顶部列出当前对话里排队中、处理中的照片，点击文件名可以跳转。后台修图完成时，工作台会保留你正在查看的照片。

底部图库队列中，缩略图右上角的时钟表示排队中，转圈表示处理中。成功提交后会出现蓝点。点击带蓝点的缩略图或用上一张、下一张切到它即可消除提醒。若结果带有修形方案、交互画布或人像微调控件，工作台会同时打开「调色 → 智能」。刷新页面不会清除蓝点。每个对话单独记录已读状态。

各对话共享照片历史。两个对话基于同一版本修同一张照片时，先提交的结果会保存，另一个请求会显示「已过期」。如需继续，在新版本上重新发送。

打开普通浏览器地址时，默认显示「未绑定对话 · 仅排队」。右侧面板提示断开时，请在原对话重新打开工作台，以取得新的绑定链接。参见[交互协议](bridge.md#conversation-routing)。

- [人像设计示例](../examples/custom_portrait.py) 在渲染引擎之外定义了四个有方向的椭圆推拉点和一张弧形网格。按画面左右分别调整，保护五官、耳饰。两侧的动作可以不同。实际布点见 [示例参数](../scripts/portrait_fixture.py)，只适用于这张照片。
- 每个控制项可同时驱动若干 `pulls` 和 `fields`。可用任意计算方法求网格，如轮廓拟合或样条。通过 `s.field(xy, rect)` 登记 float32 网格，格式为 H × W × 2，单张上限 128 MiB。每个输出像素从「位置减位移」处采样，正方向为右和下，单位为全尺寸像素。多项位移合并后从同一底图采样。局部网格用矩形边界，边缘可将位移平滑降为零。
- `pins` 的核心只抵消本方案的位移，外缘平滑过渡。手动拖动和调色独立。需要固定所有编辑后的 RGB 时可用「锁定选区内的像素」。`s.design` 可选 `scope='inside'` 或 `'outside'`，发布时冻结当前蒙版。默认 `'free'` 可在整张照片上布点。
- 支持 `<WarpEditor />`、`<WarpDifference />` 和 `<Slider bind="warp.left" />`。方案与面板可并入同一次写入。一个版本持有一套自主方案，追加设计时可向现有方案添加控制项。换方案前注意面板中旧的绑定。
- CLI 支持 `design`、`field`、`tune`。用 SDK 可只预览，或一次提交整套方案。下例读取当前示例，用一张全分辨率局部预览建议值，默认不会写入版本。

```python
from photocore import Studio
s = Studio()
doc = next(r['id'] for r in s.docs() if s.get(r['id'])['state'].get('warp'))
d = s.get(doc)
plan = d['state']['warp']
values = {c['id']: c['suggested'] for c in plan['controls']}
png = s.view(doc, head=d['head'], rect=[0, 0, min(768, d['meta']['w']), min(768, d['meta']['h'])], patch={'values': values}, format='png')
# 在内存中预览新设计可传 patch={'warp': new_plan}
# d = s.design(doc, d['rev'], new_plan, panel='<WarpEditor />')
# d = s.tune(doc, d['rev'], **values)
```

## GPU 加速

点顶栏「计算设备」或运行 `.\pc.cmd doctor` 查看已实际加载的后端、上次用时、底图缓存和错误回退。未运行的模型按需加载。首次初始化和换照片会有额外耗时。

| 路径 | 执行方式 |
| --- | --- |
| 位移、调色、LUT、图层 | OpenCL 融合渲染，按显存预算缓存底图。局部位移网格只上传覆盖范围，输出缓冲复用。小图、超预算或设备异常时可走 C++ CPU 路径 |
| 蒙版 | C++20 负责局部采样、笔触合成、反选和羽化。大图块可复用已启动的 OpenCL 设备执行羽化与反选。工作台的“计算设备”显示缓存命中和 CPU、GPU 图块数 |
| HQ-SAM、ViTMatte | 优先 CUDA。重复点选时保留当前照片的一对特征张量，换图重新绑定。异常时先尝试普通推理，必要时转 CPU |
| RAW 显影 | darktable 独立 OpenCL 工作进程，记录设备日志。失败可用 CPU 重试，显影参数仍需执行重算 |
| 其他 | LibRaw 独立读数、MediaPipe、局部网格插值、部分蒙版运算和文件编码在 CPU 运行。外部 Python 算法自行决定设备 |

新环境运行 `.\scripts\bootstrap.ps1 -Cuda` 可选装 [CUDA 依赖](../scripts/cuda-windows.json)，校验后装入工程的 `.runtime\cuda`，不覆盖虚拟环境的 CPU 版本。有关运行库的版本匹配见 [ONNX Runtime CUDA 文档](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html)。启动前设置 `$env:PHOTOCORE_DEVICE='cpu'` 可强制使用 CPU。重启前移除该变量恢复自动。可用 `PHOTOCORE_OPENCL_DEVICE` 筛选像素渲染设备，用 `PHOTOCORE_ORT=cpu|cuda|dml` 指定模型运行环境。可选的 [DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html) 需单独安装，本机测试版只用于 HQ-SAM，ViTMatte 使用 CPU。

## 图库与磁盘

从左下角「图库」打开管理窗口。胶卷为空时，在首页点「本地图库」。以下操作在同一工程的各个窗口同步生效。

- **照片目录**　点「多选」，逐张勾选或用「全选本页」，再点「移除所选」。可跨页选择，切换目录或搜索条件会清空选择。移除只取消图库登记，保留硬盘原片和已打开的照片。重新索引所在目录可恢复登记。
- **底部胶卷**　可以多选移除，也可以点「清空胶卷」收起整条胶卷，包括当前搜索范围外的照片。切换下拉框到「已收起」，单击照片即可恢复并打开，也可以多选后点「恢复所选」。原片、修图历史和导出文件均保留。SDK 的 `docs()` 仍可列出全部工程照片，`closed` 为真表示已从胶卷收起。
- **磁盘占用**　查看工程大小、磁盘可用空间、各类文件占用和可清理容量。外部链接的原片不计入工程大小。确认「清理缓存」后显示实际清理的文件数和字节数。只处理工程缓存目录中的可重建文件，跳过未知文件、链接和使用中的文件。下次预览或分析时会重新生成所需缓存。

在项目目录运行。索引只登记路径、日期、格式和大小。滚动时才解码缩略图，打开某张时才生成 16 位工作底图。单张 4200 万像素 RGB16 约占 240 MiB，历史、保护区、补丁、工作缓存和导出还会占用空间。重复登记同一目录可以刷新索引。

```powershell
.\pc.cmd doctor
.\pc.cmd docs
.\pc.cmd index 'C:\Pictures'
.\pc.cmd catalog sample
.\pc.cmd open <图库条目ID>
.\pc.cmd link 'C:\Pictures\某张照片.jpg'
```

对其他实际照片目录使用 `.\pc.cmd index 'C:\Pictures\Other' --recursive`。只想看一层时省去递归参数。不要把所有扫描结果一起导入。索引会避开系统目录、工程目录、符号链接和目录联接。某些加密、离线和无权限目录可能不可读。图库登记与编辑工程分开，刷新索引不会删除历史。

默认工程为 `data/Studio.pcore`。SQLite 保存元数据和版本。objects 是按内容寻址的图像和蒙版。cache 包含代理图及模型特征。develop 保存显影配方，exchange 保存显式创建的局部素材包。工程、缓存、模型、日志和测试截图已加入 Git 忽略。工程仍含私人照片、原路径、配方与本机缓存。备份时请连同链接的原片一起保留。

## Codex 与类 MDX 面板

CLI 与 SDK 随工程提供。MCP 通过本地 stdio 桥接，支持查询、编辑、画布和消息工具。无需修改全局配置即可使用 CLI。按需注册时，启动程序指向项目内 `.venv\Scripts\python.exe`，参数为 `mcp_bridge.py` 的绝对路径。先启动工作台。示例路径请按安装位置替换。

```toml
[mcp_servers.photocore]
command = 'C:\src\LatenForge_MCP\.venv\Scripts\python.exe'
args = ['C:\src\LatenForge_MCP\mcp_bridge.py']
```

编辑按文档 rev 校验，head 指历史节点。版本冲突时先读最新状态。面板通过完整组件块逐次推送，支持替换、追加和按原文替换一个片段。控件只绑定已注册字段，不能执行 JSX、脚本或任意模块。面板更新不改变像素，局部视图按图像内容复用。参考 [人像面板](../examples/portrait.panel)、[曲线面板](../examples/curve.panel) 和 [SDK 实现](../photocore.py)。

「修形」顶部的预设用于表达需求。选中后会提示照片尚未改动，点击「发送」才会请求 Codex 定制处理方案。

「调色 → 智能」展示当前照片已经生成的方案。假如 Codex 针对这张照片设计了下巴弧线和两侧轮廓，可以把左右两侧做成一张[可拖动的示意图](../examples/panels/jaw.json)，另外用下方组件调节下巴。拖动时照片实时更新，松手保存一次，按 Esc 取消本次拖动。整个微调过程无需再发消息。

```xml
<Portrait category="face" section="脸型" label="调整下巴" bind="warp.curve" />
<WarpDifference />
<CompareView />
```

`bind` 指向已有参数，示例中的 `curve` 由该方案定义。分类、子页和标签用于选取示意图。自定义名称也可使用，找不到对应示意图时显示普通滑块。旧版未绑定的 `<Portrait />` 会优先显示已有修形方案的编辑器。

| category | 可选的 section |
| --- | --- |
| face | 脸型、比例、面部、眼睛、鼻子、眉毛 |
| mouth | 嘴型 |
| skin | 肤质、肤色、祛瑕、祛纹、面部丰盈、面部提拉 |
| body | 一键身材、比例、局部 |

```python
from photocore import Studio
s = Studio()
doc = s.docs()[0]['id']
d = s.get(doc)
roi = s.view(doc, rect=[300, 250, 768, 768], format='png')
# 单独更新面板仅改变 panelRev。图片调整使用 rev。
d = s.edit(doc, d['rev'], 'ui', '追加角色面板', mode='append',
           text='## 局部检查\n<MaskEditor />\n<CropView />\n<CompareView />')
d = s.edit(doc, d['rev'], 'segment', '目标', kind='hq', points=[[.4, .5, 1], [.6, .7, 0]])
d = s.edit(doc, d['rev'], 'stroke', '手工补选',
           stroke={'kind':'path','mode':'add','path':'M 320 180 L 510 190 C 540 280 420 340 320 180 Z'})
```

| 用途 | 接口 |
| --- | --- |
| 查找与查看 | pc_catalog、pc_open、pc_link、pc_docs、pc_get、pc_view |
| 原始数据及定位 | pc_raw、pc_landmarks |
| 编辑和面板 | pc_edit、pc_panel、pc_design、pc_field、pc_canvas |
| 双向通信 | pc_connect、pc_contexts、pc_next_event、pc_finish_event、pc_apply_event、pc_progress |
| 计算设备 | pc_compute |
| 局部候选与导出 | pc_prepare、pc_candidate、pc_export |

- 观察源可选 current、original、base、diff、warp_diff、mask、overlay。原片视图是导入时的 RGB 底图。rect 是左上角及宽高，单位为正向工程像素，每次最多 1600 万像素。HQ-SAM 的点、框和 MCP 关键点使用 0 到 1 坐标。Python 的 s.landmarks 默认换算成工程像素，pixels=False 保留归一化坐标。SVG 是闭合绝对 M、L、C、Z。蒙版还接受 brush、polygon 和 subtract 模式。
- `pc_view(doc, rect=[x,y,w,h], preview_edge=512)` 可缩小局部预览，彩色返回 JPEG，蒙版返回 8 位 PNG。省略 `preview_edge` 仍可获得原尺寸 16 位 PNG。坐标均按原尺寸计算。
- 用 `pc_get(doc, compact=True)` 查版本、接管状态和笔数。给 `pc_edit` 传 `{"op":"strokes","file":"C:/work/selection.json"}` 可一次添加多笔并统一撤销。UTF-8 的 .json 文件放笔触数组，.path 文件放单条闭合路径。每个文件最大 8 MiB，每张蒙版最多 500 笔。修改首笔透明度可用 `{"op":"stroke","index":0,"stroke":{"opacity":0.6}}`。
- `s.raw(doc,'sample',x=0,y=0,w=8,h=8)` 直接走 rawpy/LibRaw，坐标为未旋转的可见传感器区域。inspect、unpack、thumbnail、histogram、clipping 可独立调用。切勿将传感器坐标直接当成画布坐标。
- 面板组件包括 Slider、PointEditor、CropView、MaskEditor、CompareView、Histogram、Reset。Slider 支持 tone.ev、tone.localEV、mask.feather、points.0.dx、points.0.dy、points.0.r、custom.xxx 等。示例内的任一控件可用本地 API 动态增加。
- 可审核 [曲线示例](../examples/curve.py) 后调用 `.\pc.cmd install <文档ID> '@examples/params.json' --base <rev> --file examples/curve.py --panel examples/curve.panel --trust-code`。扩展只经本地 SDK 或 CLI 安装，按哈希确认。Python 子进程使用本机用户权限，**没有操作系统沙箱**。只载入自己信任的代码。单次限时 75 秒，输入与输出为同尺寸 RGB uint16。
- 生成式编辑可通过 `packet=s.prepare(doc,d['rev'])` 得到本地 RGB 局部、灰度蒙版、透明编辑区域和原图坐标。按需在外部图像工具得到结果后，用 `s.patch(doc,packet['base'],path,packet['rect'])` 导入。默认尺寸不符会拒绝，显式 resize=True 仅允许宽高比误差在 0.5% 以内。采用原始蒙版乘以候选 Alpha。迟到的结果不会覆盖新版本。该接口不自行向外部服务发送图片。

## 自定义算法与共享内存

Codex 可以为每张照片编写独立的 `render(image, params)` 函数和面板。首次使用时，工作台按照片 ID 和脚本内容哈希启动独立进程。拖动滑块时，进程复用已加载的模块，每次接收新的参数和 RGB16 图像。图像通过共享内存传递。换图或切换算法版本时，工作台会选用对应的进程，撤销和导出旧版本时也遵循这条规则。

- 可以把只读查找表保存在模块中。渲染结果应只取决于输入图像和参数，避免把上一帧的像素、计数器或临时文件当作下一次渲染的输入。
- 工作台最多保留两个进程。空闲 120 秒后自动退出，名额不足时先回收最久未使用的空闲进程。每个进程最多复用 24 MiB 的共享缓冲区，更大的图像在本次调用结束后释放共享内存。
- 每次调用都会核对脚本哈希和本机信任记录。超时、崩溃或输出格式错误时，工作台丢弃本次结果，下一次调用会重新启动对应进程。
- 运行 `.\pc.cmd doctor` 或调用 `pc_compute()`，可在 `custom` 字段查看当前进程数、忙碌进程数和服务启动以来的进程启动次数、成功渲染次数及超时次数。

## 开发与验证

安装说明见[中文快速开始](../README.zh-CN.md)。

[测试和本地验收](../VALIDATION.md) · [面板与消息](bridge.md)
