# PhotoCore 代理接口

这里提供可组合的修图工具。根据用户、原片和当前工程选择操作，预设和自动定位都可跳过。程序没有固定的修图顺序。

- 成片须以原片为基础，ImageGen 仅用于参考或局部合成，整幅生成图即使回填工程或微调后也不得交付。
- 用 Latent Forge 修图时，默认在当前 Codex 对话右侧打开 WebUI。通过 `pc_link(path)`、`pc_open(source_id)` 或 `pc_get(doc, compact=True)` 选定照片后，首次看图或编辑前，将结果的 `codexPanel` 对象直接作为参数调用宿主工具 `mcp__codex_app__open_in_codex`。使用 Python SDK 或 CLI 时也要执行这一步。参数形如 `{"placement":"right","target":{"type":"browser","url":"http://127.0.0.1:7926/?doc=<文档ID>"}}`，使用实际返回的 URL。
- 已打开对应面板时复用。同一任务切换照片由「跟随 Codex」处理，不为每次操作新开标签，不强制切换用户固定的照片。看图、试调、编辑和导出自动同步，无需轮询。工具之外的长任务可选用 `pc_progress`。
- 仅查询文档或诊断、用户要求静默或未返回 `codexPanel` 时不打开面板。批量静默运行可设置 `PHOTOCORE_AUTO_UI=0`。宿主工具不可用时，给出 `codexPanel.target.url` 并继续工作，禁止自动启动外部浏览器。
- 工作台按需启动。手动运行 `.\Start-PhotoCore.cmd` 仅启动服务。`.\pc.cmd doctor` 和 `.\pc.cmd docs` 可查询服务、计算设备和当前文档。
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
