# 人像审美特征库 · 编码代理使用说明

[控件目录](../app/portrait_controls.json)保留修形面板的名称、分组、顺序、单双向和分侧方式。[后端特征库](../app/portrait_features.json)按稳定 ID 逐项描述审美意图、测量方法和可选做法。两者由 [app/portrait.py](../app/portrait.py) 对齐。网页只使用控件目录，浏览器回执和面板设计任务都不接收特征说明。

| 分类 | 风格及效果卡片 | 双向调节 | 单向调节 | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 修脸 | 16 | 39 | 8 | 63 |
| 嘴型 | 6 | 8 | 2 | 16 |
| 美肤 | 16 | 0 | 30 | 46 |
| 美体 | 23 | 0 | 0 | 23 |
| 合计 | 61 | 47 | 40 | 148 |

## 领取与查阅

人像请求入队时，后端仅将本次所选项写入私有的 `photoGuidance.portraitGuide`。领取后先读原请求，复核人物序号、区域、照片版本、本次文字和保护要求。根据原片选择实际控制点、位移场、明暗、局部修复或单图算法。不要将库中的强度直接当作修形通道值。

- `source=enqueue` 表示定义在发送时随工作指令一起冻结，重试相同请求号不改变定义。
- 旧服务返回的修图请求若已有 `photoGuidance` 却缺少特征说明，更新后的 SDK 可在领取时从本机内置库补充，标记 `source=claim`。这个兼容路径不重读用户偏好、不改写旧快照和数据库。已有说明一律原样使用。
- `selections` 保留原始 `portrait` 数组的零基序号、方向、画面侧别、绝对强度和参考量。通过 `id` 查 `features`。仅有旧版 `preset` 时，未给出的序号、方向和强度为空。零强度跳过。遇到未知项按原始需求理解，不能只凭重名标签套用其他组的说明。
- `overlaps` 的每组序号提示可能共用同一侧的调整。保留不同目标，优先落实用户明确的局部微调，合并同一变化。相反方向不要机械相加。画面左右两侧的独立要求分别处理。
- 面板直接预览和保存当前可用项。用户明确点击发送后，代理可以用 `op=design` 或混合 `op=edit` 提交进一步优化。读 `photoGuidance.portraitContext.baseline` 确认已渲染的项目，按 `applied`、`pending` 区分已应用和待处理的 `portrait` 零基序号。只优化剩余偏差。
- 纯文字的 `mode=free` 没有隐含滑杆指令。结合原文、照片和 `photoGuidance.aesthetics` 工作。可选的 `references` 提供最多五个相关词条供查阅，遇到否定、类比或歧义时以原文为准。代理仍可自主决定方案和算法。

纯文字请求可用 `pc_portrait_features(query="幼态")`。参数支持完整的 ID、中文标签、组名或“组名 · 标签”。空参数只列索引，同名查询返回所有候选。Python 也能免启动服务进行查阅。

```python
from app.portrait import lookup

look = lookup("style.youthful")["features"][0]
eyes = lookup("修脸 · 眼睛")["features"]
matches = lookup("大小")["features"]  # 眼睛、鼻子、嘴型分别定义
```

## 判断和测量

| 字段 | 如何使用 |
| --- | --- |
| `goal` | 判断这项选择希望改变的视觉关系，避免扩大范围 |
| `measure` | 找到主要观察量、对应端点和比较尺度，按原片局部取基准 |
| `strategy` | 根据照片选取合适方法，可换方法或只做其中一部分 |
| `at100`、`unit` | 以满强度参考量计算本次主指标的建议变化幅度 |
| `protect` | 核对同一器官的其他维度、身份特征和邻近物体 |
| `when` | 判断角度、表情、遮挡、分辨率和光照是否支持调整 |

`reference = at100 × abs(value) / 100`。方向单独读取。第 3 版用真人样片测量可用空间和局部明暗、颜色与纹理余量。工程阈值与风格意图仍是编辑建议。没有可信基准、原片已符合目标或用户要求保留对应部位时，可以减量、改用其他视觉线索或不动该项，简述取舍。

- **几何**　统一到同一张正向原片的像素坐标。MCP 的归一化横、纵坐标分别乘画布宽和高。SDK 的 `landmarks` 默认已换算成像素。面部横纵轴随人物姿态确定，旋转方向以观看画面为准。对双侧部位先确认坐标与画面左右的对应关系。标为“总宽度”的变化只计算一次，标为“单侧位移”的按选定侧计算。比值的百分比是相对原比值的变化量。
- **明暗与颜色**　使用相同色彩配置、白点和同类受光区域。L*、a*、b* 以 Lab 坐标差表示，增加 a* 偏红，增加 b* 偏黄。亮度差和纹理反差的百分比以同区域原有反差为基准，尺度和取样窗口前后一致。基准过小或通道剪切时避免按比例放大。
- **复核**　按需查看原尺寸局部、全图及 `warp_diff`，检查目标方向和幅度，重点看轮廓连续性、眼神、唇齿、皮肤纹理、衣物接缝、背景直线和相邻人物。单张照片只能支持可见投影的判断，卡片里的“3D”表示立体观感。

## 第 4 版逐项复核与综合风格

[复核表](../app/portrait_review.json)逐项给出 148 组可见边界和幅度上限依据。[候选分支](../app/portrait_plan.py)为其中 39 项补充 79 条可独立测量的路径，覆盖修脸 13 项、嘴型 4 项、美肤 16 项和美体 6 项。其余 109 项保留单个主要测量，另核对范围、方向、参照量和保护区。网页不加载这两份文件。

| 选择 | 先观察 | 可采用的局部线索 |
| --- | --- | --- |
| 英气 | 眉眼方向、鼻背光向、颧颊和颌颏转折 | 眉色、眉尾倾斜、眉峰、眼尾、山根、鼻背、颧颊弧、颌颈边界、颏弧。浓眉可直接跳过眉色 |
| 少年感 | 眉弓舒展度、眼下与颊面、颌缘支撑 | 平顺眉身、整理尾向、减轻眼下暗沉与颊面杂色、柔化局部碎弯或保留清楚颌缘 |
| 幼态 | 下庭余量、颏底圆度、颊面承托和眼裂形态 | 下庭、颏弧、颊颏转折、面中受光、眼高、眉眼净距。短颏或张口可跳过缩颏 |
| 冷白、粉白、暖白 | 同光向皮肤中调的颜色及亮度 | 分别算色度和提亮。原有红度、冷暖与高光余量独立判断 |
| 一键祛纹、丰盈、提拉 | 各区的真实纹宽、凹面或移动净距 | 采用各区专用公式，同一位置优先采用用户显式选择的局部项 |

1. 先看用户要求、`goal`、`technical.scope` 和 `limit`。主测量的 `primaryOperation`、`q`、`lock` 和 `Δxy=0` 只管该测量。综合项的 `operation`、MediaPipe 索引和路径覆盖全部候选范围。用户保护区全局生效。
2. `technical.branches` 包含候选的适用条件、测量、定位、公式、限幅和校准。只展开一层。每个 `targets` 记录以原始选择的 `index` 和候选 `id` 配对。计算式为 `qᵢ = 选择方向 × 增益ᵢ × at100ᵢ × 强度 / 100`，百分比再除以 100。负增益反转该分支方向。直接读取目标值时不再乘增益或滑杆。
3. 每个候选用自己的 `basis`、`radius`、条件与可见净空。可选 `visibility` 为人工判断的可信可见权重，`remaining` 为目标余量绝对值，单位同 q。最终取同号的 `min(|q限幅后| × visibility, remaining)`。看图确认 `skipIf` 可使单一测量归零，其他分支继续评估。没选的部位没有最低改动量。
4. `excludeSides` 记录已明确选中的同名局部控制侧。单侧冲突时分别评估两侧，整对请求默认停用该候选。其他重叠区域按实际共用量只做一次。可另写算法、改变支撑域、选其他视觉线索或保持原样。只处理一个区域时简述其他关键区域无需调整的依据。

```python
from app.portrait_calibration import suggest

# 假设选择「英气」35，确认眉毛已浓。尺寸仅为本例的测量值。
s = guide['selections'][0]
color = suggest(guide, s, scale_px=780, free_px=50, conditions=['dense_brow'])
tail = suggest(guide, s, component='brow.tilt', side='left', scale_px=175, free_px=36)
jaw = suggest(guide, s, component='face.jaw_edge', scale_px=780, free_px=42)
# 眉色为零。眉尾以度表示，颌缘以原明暗差比例表示。是否采用由代理看图决定。
```

### 参考资料与适用边界

- [面部印象综述](https://pmc.ncbi.nlm.nih.gov/articles/PMC5473630/)将眼眉、脸部圆度和颏长列为影响幼态观感的多种线索。[眉形与脸型造型示例](https://www.vogue.com.cn/beauty/news_1945d9249c304421.html)只用于比较眉势与下颌的搭配。
- [五官局部反差研究](https://pmc.ncbi.nlm.nih.gov/articles/PMC3590275/)按部位和色彩维度测量眉、眼、口与邻肤的反差。[皮肤色彩与表面纹理研究](https://pubmed.ncbi.nlm.nih.gov/21332921/)分别评估色块和表面起伏。两者的样本与评价任务均有范围限制。
- [非对称光影与立体观感](https://journals.plos.org/plosone/article?id=10.1371%2Fjournal.pone.0055865)和[近距离摄影变形](https://pubmed.ncbi.nlm.nih.gov/37543968/)用于提示先核对照明和透视，再判断几何改动。
- 英气、少年感和幼态是用户选择的造型意图。资料支持观察线索。分支增益来自工程设计，第 3 版真人数据只校准各自原测量的可用尺度。尚未进行综合风格的偏好评分或独立盲评，不据此推断年龄、性格或理想比例。

### 本机直调

第 4 版直调的位移来源、方向对应、力度计算和验证范围见[人像直调的几何与验证](portrait-geometry.md)。下文 v2 与 v3 的数值用于理解历史图层和未采用拟合网格的局部处理。

进入修形时 WebUI 异步调用 `GET /api/portrait-axes/{doc}?kind=face`，切换美体时用 `kind=pose`。复用 [Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker?tab=Python) 和 [Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?tab=Python) 的本地关键点缓存。按当前人物的可见性和本机分割结果计算可用项。返回底图标识、模型类型和各人的可用控件 ID 与侧别。

[本地方案](../app/portrait_recipes.py)覆盖修脸 63 项、嘴型 16 项、美肤 46 项和美体 23 项。脸部和身体的人物序号分别计算。多人身体、重叠人脸、不可见关节、出画部位和局部蒙版不足的项目可能需要通过 Codex 单独处理。

- v4 先构建逐人的局部方案，再用[拟合网格](../app/portrait_atlas.py)替换有参考数据的几何部分。其余项目沿用局部坐标中的平移、缩放、转动、曲线或明暗纹理处理，按类别和方向计算响应。旧的 v1 至 v3 操作仍按各自冻结的参数回放。力度 35 是点选卡片时的初始值。各分支带独立方向、范围和相对权重。可见性不足时省略该分支。
- [像素处理](../app/portrait_fx.py)使用底图坐标下的局部蒙版。脸部皮肤处理排除眼、眉、唇与头发等区域。在场景线性 RGB 中先做局部处理，再让形变带动同一处纹理。保存时冻结所选区域、增益、几何和蒙版引用，历史回放无需重新识别。
- 本地研究归档就绪后，用 `python -m scripts.portrait_study.check_catalog` 检查各项在适用照片上的非零响应和两档强度。该检查只验证执行链和数值变化。下面的曲线检查专门针对原 17 项。

[数轴拟合](../app/portrait_axes.py)以眼轴建立局部坐标，用邻近边缘对齐可见脸缘。依据[像素蛋糕面部重塑说明](https://www.pixcakeai.com/guide/125956)区分控件意图。[醒图官网](https://www.retouchpics.com/)只用于了解工作流程。实现和行程由本项目设计，未取得这两款软件的内部参数或配对输出。

| 控件 | 实际驱动位置 | 保护与联动 |
| --- | --- | --- |
| 瘦脸 | 太阳穴下至颏侧连续内收或外扩，软颊附近最强 | 按嘴角到脸缘净距限定每侧行程，避开唇线、眼尾和鼻翼 |
| 颧骨、下颌 | 分别以颧弓和下颌角为主峰 | 颧骨不动颌角，下颌不动颧弓 |
| V 脸 | 颧下至颏侧逐渐增大横移，负值外扩，正值内收 | 保留颧宽和颏尖高度，收束到颏底前归零 |
| 下巴长短 | 沿颏弧整体改变唇颏沟以下的长度 | 唇颏沟与口裂固定，颏缘两侧渐退 |
| 眼宽、内眼角、外眼角 | 眼宽同时牵引两端与上下睑，独立眼角只改变对应一端 | 按虹膜环最大半径锁定眼球，避开眉尾和鼻根 |
| 眼睛倾斜 | 眼头、眼尾反向运动，参考分配为 38% 和 62% | 按左右眼局部法向校准，保持视线 |
| 眉峰、间距、长短 | 由上下眉缘拟合中线，分别驱动眉弓、内段和外段 | 保持眼睑和眉间中线，眉尾顺原切线伸展 |
| 鼻翼 | 沿鼻翼至鼻孔外缘连续横移 | 鼻尖、鼻小柱和唇峰固定 |
| 嘴宽、微笑 | 嘴宽向两侧渐进伸展，微笑从原有唇缝向外弯起 | 两侧分别考虑原有笑意，锁中央唇缝和鼻底 |
| 丰上唇、丰下唇 | 在同一唇轴坐标处测外缘到内缘厚度，分别带动上、下唇弧 | 锁定内缘与口角，短唇颏沟限制下唇行程 |

直调 v2 将 `x=value/100` 映射为 `x·(0.85+0.8|x|−0.65x²)`。满档目标取条件校准参考量、本人实测尺度和 `TRAVEL` 乘积，再受所在部位的几何余量限制。转角先换为弧度，单眼眼宽的总变化分给两端。[位移计算](../app/portrait_flow.py)对每条路径做保形三次插值，内外侧分别羽化。以每个脸宽 440 格采样速度场，按区域和侧别限制梯度，再用三次缩放平方积分逆向采样偏移。与手动点和代理方案共用一次图像重采样。代理的蒙版和固定点只约束该方案。代理仍按现有成片选择方法和剩余幅度，勿将直调增益再乘到代理的 `selections.q`。

拖动时 `patch.axes={master,values:[{person,id,side,value}]}` 替换直调层，传全部非零项。服务端冻结增益、路径和保护范围，历史与导出不再依赖检测模型。相同值的旧版控制点默认原样重放。可在 `patch.axes` 增加 `refit`，取人物零基序号，只重算这名人物可用的旧版项。按住预览仅请求临时帧，应用写一次历史。单侧解除联动时保留另一侧已冻结的几何。

有本地研究归档时运行 `python -m scripts.portrait_study.check_axes`。原校准留出分组中的 192 张图有 71 张通过直调姿态门槛，含 28 张中性正脸、28 张正面微笑和 15 张 IMM 光照或表情照。以 30、65、100 三档测试 16 个双向控件和单向微笑，另测两种满档组合。7,171 组覆盖位移方向、幅度递增、轮廓峰值、虹膜与唇缘保护及网格局部面积。此次网格面积比为 0.3485 至 2.2023。该分组已用于修正边界情况，属于回归检查。它不评估偏好或商用软件等效性，也不保证识别镜框、发丝、手部遮挡或背景中的直线。

## 第 3 版样片校准

运行时由后端将[第 2 版基础定义](../app/portrait_features.json)与[第 3 版校准数据](../app/portrait_calibration.json)按 ID 合并。直接读快照或 `lookup` 的 `at100`，不要再乘校准比。旧快照仍按发送时的标尺。详见[校准方法和数据来源](portrait-calibration.md)、[逐项结果](portrait-calibration-results.md)。

1. 先读 `technical.scope`、`lock`，按可见区域划定核心和不得越过的边界。用 `calibration.basis` 对应的实测像素长度乘 `radius`。这个宽度用于几何项的衰减过渡或外观项的局部测量半径，优先于相同维度的旧示例。它不能改变目标部位。
2. `conditions` 提供微笑、斜侧、两颊光差和投影比例等适用分组。满足多项时强度和半径各取较小值。在没有相应分组的侧脸或遮挡照中，不把正脸比例强行迁移。对 `evidence=proxy` 的项目先看原尺寸目标。
3. 可按以下方式估算。示例假设已选眼尾上扬 50，眼宽 100 px，至固定区有 20 px。在微笑样片组中得到约 12.51 px 的过渡宽度和 0.67° 的建议角度。之后仍由代理按原图设计和预览。

```python
from app.portrait_calibration import suggest

item = next(s for s in guide["selections"] if s["id"] == "eye.tilt")
hint = suggest(guide, item, scale_px=100, free_px=20, conditions=["smiling"])
# hint["q"] 直接替代该项原 q。若给出 peak_px，传入原 q 对应的预计最大位移。
```

## 技术字段

代理先用 `selections[i].id` 读本项 `features[id].technical`，再读同一快照中的 `geometry`。纯查询返回的 `features` 是候选列表。旧版快照缺少技术字段时可按 ID 查询补充，保留原指令、方向和强度。程序不解析公式文本或自动套用变形模板。

| 字段 | 代理要做的事 |
| --- | --- |
| `operation` | 识别主要手段。可选形变、明暗、颜色、纹理、修复或组合。先判断用户的目标能否通过该手段实现。 |
| `mediapipe`、`paths` | 按模型分开取点。编号为零基，`F33/263` 表示两个面部点，`P11/12` 表示两个肩点。仅按 `geometry.face.paths` 连线，不能顺着升序编号连接。 |
| `locate`、`scope` | 用点找搜索区域，沿真实边缘或同光照像素细化，确定核心、支撑范围及衰减。缺少虹膜环、发际或衣物边缘时独立判断可见性。 |
| `direction`、`strength` | 按本项的基准长度、角度或色差计算候选变化。若 `Δxy=0`，保持几何位置，只处理外观。 |
| `lock` | 区分零位移、零处理权重和整体随动保形。叠加时还要扣除用户要求保留的区域、前景遮挡物及旁人。 |
| `check` | 在相同视角和缩放比例下复测目标，再看全图是否仍是本人、姿态和表情是否自然。 |

### 从请求换算到原图

`selections[].q` 已包含方向和单位换算。按解析后的 `direction` 取符号，双向第一端取负，第二端和单向增强取正。百分比乘 `0.01`，角度与 Lab 点数保留原单位。正负描述滑块端点，实际向量和颜色增减看 `strength`。已有 `q` 时不重复乘滑块。旧预设的 `q=null` 表示待判断。

- `face.jaw_width` 画面左侧收窄 40，`at100=2.33%`，得 `reference=0.932`、`q=−0.00932`。若颌宽 `J=500 px`，按 `qJ·O` 将左颌角朝内移 4.66 px，右侧锁定。若两侧都选，每侧各 4.66 px。对于 `contour.cheeks` 等定义为总宽度变化的项目，按本项公式分摊。
- `eye.tilt` 眼尾上扬 50 默认得 `q=0.905°`。画面左侧外眦相对内眦向左，`s=−1`，右侧相反。对两侧各用 `R(−s·q)`，两眼眼尾均向上。图像纵轴朝下，旋转角转弧度后代入三角函数。
- `tone.cool` 增强 50 得 `q=1.19`。同光照中调的候选值为 `Δb*=−1.19`，保留唇色、眼白和环境中性点。不能把色度值解释为像素或再乘 50%。

### 取点和接入

[坐标辅助函数](../app/portrait_geometry.py)接受 `lookup` 结果或领取的第 2 版及以上说明，仅汇总本次需要的点、参考轴和路径。下面的片段用于已完成选图且已核实目标人物序号 `person` 的脸部请求。

```python
from app.portrait_geometry import anchor_pixels

guide = event["photoGuidance"]["portraitGuide"]
meta = s.get(doc)["meta"]
faces = s.landmarks(doc, kind="face")  # Python SDK 默认全尺寸像素
anchors = anchor_pixels(guide, size=(meta["w"], meta["h"]), face=faces[person])
points = anchors["face"]["points"]  # {整数编号: (x, y)}
missing = anchors["face"]["missing"]
```

使用 `pc_landmarks` 或 `pixels=False` 返回的数组时传入 `normalized=True`，以正向画布宽高分别换算 x 和 y。需要身体时另取 `pose`，核实头肩对应后传入同一个人的 `pose=poses[person_pose]`。不要假定两个模型的人物顺序一致。缺失、非有限和越界点不会钳制到画幅边缘。模型可能为遮挡部位给出有效数字，仍须看图。底图的点须与当前已有修形对照。

公式的 `Δp` 是从原点到目标点的前向位移。控制点按实际工具约定提交。使用 `Studio.field` 时在目标网格 `y` 上记录 `y − 源坐标`，非均匀形变需要先求逆映射。可自主选用分段刚性、局部稠密场、蒙版或单图算法。预览时检查边界过渡和网格是否翻折。技术说明只帮助设计方案，不增加任何自动提交。

### 三个容易重复的组合

| 组合 | 处理示例 |
| --- | --- |
| 幼态 35 + 下巴长短 | 幼态以颏底上移占原下庭高度的 1.4% 为观察参考。若原下庭高 300 像素，对应 4.2 像素。明确指定保留下巴时，可只改善面颊明暗，不能把这个量换算成眼睛放大率。 |
| 眼间距 + 画面左眼距 | 前者以双内眦总间距作基准，后者看所选眼中心与面部中轴的距离。先确定左眼所需的方向和位移，再判断右眼是否需要配合。 |
| 祛法令纹 + 法令纹 + 面部丰盈中的法令纹 | 分别指宽暗影、窄线折痕、周围凹面。按原片真实存在的层次分配处理，检查微笑时鼻翼与嘴角的结构。 |

## 人像观感研究如何用于复核

下列研究支持选择观察对象。右列是供代理按原片取舍的工程做法，不能从实验样本推导出通用审美分数、理想比例或滑块强度。保持拍摄角度、裁切、显示尺度和光照基准一致，分别看局部测量和整张照片的观感。

| 观感线索和研究边界 | 对应的 `technical.check` 和处理取舍 |
| --- | --- |
| [眉位与眼形错觉](https://pubmed.ncbi.nlm.nih.gov/26422901/)的实验中，眉眼更近会让眼睛显得更大，眉势还会影响眼睛看起来的倾角。[眼影与观看距离实验](https://pubmed.ncbi.nlm.nih.gov/25852522/)也涉及眼睛的表观大小。 | `eye.size`、`eye.tilt`、`brow.vertical`、`brow.tilt` 先检查合成后的全脸，再决定是否仍需改变睑裂。实际开口量与看起来的大小分开记录。 |
| [视线方向与面部线索](https://pubmed.ncbi.nlm.nih.gov/32279602/)显示，即使眼区不变，头朝向线索也会改变观者判断的注视方向。 | `face.rotation`、`eye.spacing`、`eye.pupil` 先核对虹膜、露白和眼睑，再带上鼻向与头部轮廓看双眼是否仍注视原处。 |
| [动态笑容实验](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0179708)同时考察角度、展宽和露齿。实验使用动态模拟表情，静态照片不能直接采用其最优参数。 | `mouth.expression`、`mouth.smile`、`mouth.width` 联合看口裂曲线、口宽和原有露齿量，保护单侧笑与闭口状态。 |
| [面部局部对比研究](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0057985)考察五官相对周围肤区的明度及颜色反差。[面部第一印象综述](https://pmc.ncbi.nlm.nih.gov/articles/PMC5473630/)涉及多种共同影响幼态感的线索。 | `style.soft`、`style.bold` 分别比较眉眼、唇和邻近皮肤，避免全局改变反差。`style.youthful` 结合下庭与颊弧判断，保留本人的年龄特征。 |
| [面部光泽研究](https://onlinelibrary.wiley.com/doi/10.1111/ics.12673)区分光泽、油亮、哑光及其面部分布。 | `finish.dewy`、`finish.matte`、`skin.glare` 分开看 T 区和两颊。用宽亮面与孤立热点区分处理对象是本项目的近似方法，需结合光源和皮肤纹理确认。 |
| [肤色分布与皮表起伏实验](https://pubmed.ncbi.nlm.nih.gov/21332921/)分别操控颜色和表面细节，原始人像样本有限。 | `tone.even`、`skin.smooth`、`skin.texture` 分别检查同光区色差和原尺寸纹理，避免用模糊掩盖偏色。 |
| [光向与头部朝向判断](https://journals.sagepub.com/doi/10.1068/p270671)及[面部明暗与形体知觉](https://pubmed.ncbi.nlm.nih.gov/8756964/)说明光向会影响面部判断。 | `face.symmetry`、`nose.root`、`volume.nose_side` 先看轮廓是否可辨和阴影是否符合原光向。不能将明暗交界直接当作轮廓或真实深度。 |
| [拍摄与观看几何](https://pmc.ncbi.nlm.nih.gov/articles/PMC4114730/)和[身体尺寸与观察角度](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.02805/full)提示要考虑投影和视点，影响会随观察条件而变化。 | `face.profile`、`figure.posture`、`body.leg_length`、`body.waist` 只比较同姿态的可见投影。保留近大远小、屈膝、承重侧和衣物厚度。 |

## 资料依据与边界

- [Google Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker?tab=Python) 和 [MediaPipe Tasks 面部连接定义](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/python/vision/face_landmarker.py)用于核对眼睑、唇、眉、鼻、脸缘和虹膜的定位范围。本项目的关键点接口保留二维坐标。虹膜环无法直接给出暗色瞳孔的边界，发际线和头发外缘也要看原图。
- [Google PoseLandmark 枚举](https://developers.google.com/edge/api/mediapipe/python/mp/tasks/vision/PoseLandmark)用于定位肩、肘、腕、髋、膝、踝。姿态点适合作为躯干和肢段方向的参考，腰线或衣物轮廓另由画面判断。
- [Armengou 等的面部测量图示](https://pure.eur.nl/ws/portalfiles/portal/101968313/s-0043-1770765.pdf#page=6)用于区分三庭、内外眼角、下颌宽和颧宽。[近摄投影研究](https://pubmed.ncbi.nlm.nih.gov/37543968/)提示拍摄距离会影响面中部比例。[关于黄金比例的综述](https://link.springer.com/article/10.1186/s40902-024-00411-2)不支持用单一比例判断理想美感，因此“黄金侧颜”和“黄金比例”都以原片为比较对象。
- [Adobe 人脸感知液化](https://helpx.adobe.com/in_hi/photoshop/how-to/face-aware-liquify.html)用于区分局部大小、高、宽、倾斜和间距。[Camera Raw 的人物蒙版](https://helpx.adobe.com/my_ms/camera-raw/desktop/edit-and-enhance-images/masking-and-local-adjustments/masking.html)与 [Adobe 纹理控制说明](https://blog.adobe.com/en/publish/2019/05/14/from-the-acr-team-introducing-the-texture-control)用于区分肤区、毛发和五官，以及中频粗糙感和细节。[CIE 1976 L*a*b*](https://cie.co.at/eilv/157)用于确定颜色参考量。项目不依赖这些外部服务运行。

## 维护

调整定义时保持 ID 稳定并更新 `portrait_features.json` 的版本。新增控件需要同时提供控件元数据与完整定义。运行 `python -m pytest -q tests/test_portrait.py tests/test_engine.py -k portrait` 检查定义、方向、侧别、组合和快照。构建网页后，使用已装 Playwright 的 Python 执行 `python -m scripts.portrait_e2e`，在临时工作台用合成图验证从选择到微调的链路。
