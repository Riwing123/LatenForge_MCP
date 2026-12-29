# PhotoCore 代理接口

这里提供可组合的修图工具。根据用户、原片和当前工程选择操作，预设和自动定位都可跳过。程序没有固定的修图顺序。

- 默认工作台按需启动。用 `pc_link(path)` 打开本地照片，或用 `pc_docs` 查已有文档。看图、试调、编辑、导出会自动同步到界面，照常调用工具即可，无需额外汇报、打开浏览器或轮询。仅在工具之外的长任务中可选用 `pc_progress`。批量静默运行可设置 `PHOTOCORE_AUTO_UI=0`。
- 手动启动可用 `.\Start-PhotoCore.cmd --no-browser`。查询 `.\pc.cmd doctor` 和 `.\pc.cmd docs` 可了解服务、计算设备和当前文档。链接 `http://127.0.0.1:7926/?doc=<文档ID>` 可直接打开指定照片。
- Python 接口在 [photocore.py](photocore.py)。工程的 `.venv\Scripts\python.exe` 已安装 NumPy。使用 `Studio().get(doc)` 读取版本和现有面板。修改以 `rev` 为基准，`head` 标识历史节点。用户接管或出现版本冲突时，保留用户的新状态。
- 用 `s.view(doc, rect=[x,y,w,h], format='png')` 读取全分辨率局部。预览可附加 `patch={'warp': plan}` 或 `patch={'values': values}`，不写历史。几何坐标以正向画布全尺寸像素为准。SDK 的 `s.landmarks` 默认返回像素坐标，MCP 的 `pc_landmarks` 和 HQ-SAM 提示点使用归一化坐标。
- 长路径可通过 `pc_edit` 的 `{"op":"strokes","file":"…"}` 一次提交本机 .path 或 JSON 笔触数组。用 `{"op":"stroke","index":0,"stroke":{"opacity":0.6}}` 只更新一笔。只查版本和笔数可用 `pc_get(doc,compact=True)`。只看局部效果可给 `pc_view` 同时传 `rect` 和 `preview_edge=512`，绘制时仍使用原尺寸坐标。
- 可自主设计任意命名的控制项、锚点、保护区及稠密位移场。每个控制项可驱动多个锚点和场。用 `s.field(xy, rect)` 登记 H × W × 2 的局部位移网格，屏幕右、下为正，量纲为全图像素。[下颌示例](examples/custom_portrait.py) 的数值和布点仅适用于示例人像。
- `s.design(doc, rev, plan, panel=...)` 可在一个版本里同时发布位移和类 MDX 面板。新方案会替换当前方案，合并时可复用现有控制项。面板可使用 `<WarpEditor />`、`<WarpDifference />` 或绑定自定义名称的 Slider。每个控制项的 `value` 是实际值，`suggested` 是可另行采用的建议值。
- `s.tune(doc, rev, **values)` 可调整已有方案。`source='warp_diff'` 用于查看自主修形引起的变化。对比无损像素时选 PNG。保护核心只约束该方案的几何形变，冻结所有编辑的 RGB 可用 protect 操作。

[使用说明](README.md) · [本机测量与复测](VALIDATION.md)

## 双向请求与面板

- 通过 pc_contexts 查看活动客户端。用 pc_next_event 领取请求，收到通知时只领取指定 ID。调用 pc_apply_event 可在原始版本一次提交编辑与回执。长任务记得续租，已取消或过期时停止该请求。
- 需要生成面板时委派给 panel_designer。仅转交摘要 brief，保留主代理的文档编辑职责。自动面板由服务另起临时 Codex 进程处理。面板变化通过 panelRev 跟踪，单独发布面板不增加照片版本。
- 使用已有字段组合交互画布。新算法可先发布新通道，随后调整面板。示例和协议见 [docs/bridge.md](docs/bridge.md)。
