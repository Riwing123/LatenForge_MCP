# Latent Forge 修图接口速查

- 工作台按需启动。手动运行 `.\Start-PhotoCore.cmd` 仅启动服务。`.\pc.cmd doctor` 和 `.\pc.cmd docs` 可查询服务、计算设备和当前文档。
- Python 接口在 [photocore.py](../photocore.py)。工程的 `.venv\Scripts\python.exe` 已安装 NumPy。使用 `Studio().get(doc)` 读取版本和现有面板。修改以 `rev` 为基准，`head` 标识历史节点。用户接管或出现版本冲突时，保留用户的新状态。
- 用 `s.view(doc, rect=[x,y,w,h], format='png')` 读取全分辨率局部。预览可附加 `patch={'warp': plan}` 或 `patch={'values': values}`，不写历史。几何坐标以正向画布全尺寸像素为准。SDK 的 `s.landmarks` 默认返回像素坐标，MCP 的 `pc_landmarks` 和 HQ-SAM 提示点使用归一化坐标。
- 长路径可通过 `pc_edit` 的 `{"op":"strokes","file":"…"}` 一次提交本机 .path 或 JSON 笔触数组。用 `{"op":"stroke","index":0,"stroke":{"opacity":0.6}}` 只更新一笔。只查版本和笔数可用 `pc_get(doc,compact=True)`。只看局部效果可给 `pc_view` 同时传 `rect` 和 `preview_edge=512`，绘制时仍使用原尺寸坐标。
- 可自主设计任意命名的控制项、锚点、保护区及稠密位移场。每个控制项可驱动多个锚点和场。用 `s.field(xy, rect)` 登记 H × W × 2 的局部位移网格，屏幕右、下为正，量纲为全图像素。[下颌示例](../examples/custom_portrait.py) 的数值和布点仅适用于示例人像。
- `s.design(doc, rev, plan, panel=...)` 可在一个版本里同时发布位移和类 MDX 面板。新方案会替换当前方案，合并时可复用现有控制项。面板可使用 `<WarpEditor />`、`<WarpDifference />` 或绑定自定义名称的 Slider。每个控制项的 `value` 是实际值，`suggested` 是可另行采用的建议值。
- 「修形」的人像预设用来收集需求，选中时只改草稿。类 MDX 智能面板用于直接微调这张照片的处理方案。按任务逐块提供已绑定的滑块、交互画布或对比控件。若已有下巴参数 `warp.curve`，可用 `<Portrait category="face" section="脸型" label="调整下巴" bind="warp.curve" />` 显示一个带图标的滑块。用户拖动应立即看到变化，无需再次发起请求。不要在面板中复制预设选择器或猜测参数。
- `s.tune(doc, rev, **values)` 可调整已有方案。`source='warp_diff'` 用于查看自主修形引起的变化。对比无损像素时选 PNG。保护核心只约束该方案的几何形变，冻结所有编辑的 RGB 可用 protect 操作。
- 主代理自主选择算法与调色顺序。自定义算法依赖输入颜色或亮度时，可以通过 `Studio.install(..., panel_hints=..., tone_stage="after")` 声明控件目标、依赖和整体调色位置。面板子代理只建议布局与顺序。查看 `panelReview` 或调用 `pc_panel_review(doc,base)` 可获得本机小图检查结果。根据实际效果决定是否调整，勿把提示当作必须执行的指令。[参数示例](bridge.md#给自定义算法提供设计信息)
- 使用已有字段组合交互画布。新算法可先发布新通道，随后调整面板。示例和协议见 [docs/bridge.md](bridge.md)。
