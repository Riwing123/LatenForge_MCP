# PhotoCore 代理接口

这里提供可组合的修图工具。根据用户、原片和当前工程选择操作，预设和自动定位都可跳过。程序没有固定的修图顺序。

- 成片须以原片为基础，ImageGen 仅用于参考或局部合成，整幅生成图即使回填工程或微调后也不得交付。
- 用 Latent Forge 修图时，默认在当前 Codex 对话右侧打开 WebUI。通过 `pc_link(path)`、`pc_open(source_id)` 或 `pc_get(doc, compact=True)` 选定照片后，首次看图或编辑前，将结果的 `codexPanel` 对象直接作为参数调用宿主工具 `mcp__codex_app__open_in_codex`。使用 Python SDK 或 CLI 时也要执行这一步。保留 URL 的 `#pc=` 片段，不向其他对话转发绑定链接。
- SDK 和 CLI 自动读取当前环境的 `CODEX_THREAD_ID`。MCP 没拿到该变量时，将当前对话的实际 ID 作为 `pc_get` 的 `thread` 参数重新取得面板链接。不猜测 ID，不使用全局 `pc_connect` 绑定右侧面板。服务重启或链接失效时重新取得链接。
- 复用已绑定当前对话的面板。同一任务切换照片由「跟随 Codex」处理，不为每次操作新开标签，不强制切换用户固定的照片。看图、试调、编辑和导出自动同步，无需轮询。工具之外的长任务可选用 `pc_progress`。
- 仅查询文档或诊断、用户要求静默或未返回 `codexPanel` 时不打开面板。批量静默运行可设置 `PHOTOCORE_AUTO_UI=0`。宿主工具不可用时，给出 `codexPanel.target.url` 并继续工作，禁止自动启动外部浏览器。
- 工作台按需启动。手动运行 `.\Start-PhotoCore.cmd` 仅启动服务。`.\pc.cmd doctor` 和 `.\pc.cmd docs` 可查询服务、计算设备和当前文档。
- Python 接口在 [photocore.py](photocore.py)。工程的 `.venv\Scripts\python.exe` 已安装 NumPy。使用 `Studio().get(doc)` 读取版本和现有面板。修改以 `rev` 为基准，`head` 标识历史节点。用户接管或出现版本冲突时，保留用户的新状态。
- 用 `s.view(doc, rect=[x,y,w,h], format='png')` 读取全分辨率局部。预览可附加 `patch={'warp': plan}` 或 `patch={'values': values}`，不写历史。几何坐标以正向画布全尺寸像素为准。SDK 的 `s.landmarks` 默认返回像素坐标，MCP 的 `pc_landmarks` 和 HQ-SAM 提示点使用归一化坐标。
- 长路径可通过 `pc_edit` 的 `{"op":"strokes","file":"…"}` 一次提交本机 .path 或 JSON 笔触数组。用 `{"op":"stroke","index":0,"stroke":{"opacity":0.6}}` 只更新一笔。只查版本和笔数可用 `pc_get(doc,compact=True)`。只看局部效果可给 `pc_view` 同时传 `rect` 和 `preview_edge=512`，绘制时仍使用原尺寸坐标。
- 可自主设计任意命名的控制项、锚点、保护区及稠密位移场。每个控制项可驱动多个锚点和场。用 `s.field(xy, rect)` 登记 H × W × 2 的局部位移网格，屏幕右、下为正，量纲为全图像素。[下颌示例](examples/custom_portrait.py) 的数值和布点仅适用于示例人像。
- `s.design(doc, rev, plan, panel=...)` 可在一个版本里同时发布位移和类 MDX 面板。新方案会替换当前方案，合并时可复用现有控制项。面板可使用 `<WarpEditor />`、`<WarpDifference />` 或绑定自定义名称的 Slider。每个控制项的 `value` 是实际值，`suggested` 是可另行采用的建议值。
- 「修形」的人像预设用来收集需求，选中时只改草稿。类 MDX 智能面板用于直接微调这张照片的处理方案。按任务逐块提供已绑定的滑块、交互画布或对比控件。若已有下巴参数 `warp.curve`，可用 `<Portrait category="face" section="脸型" label="调整下巴" bind="warp.curve" />` 显示一个带图标的滑块。用户拖动应立即看到变化，无需再次发起请求。不要在面板中复制预设选择器或猜测参数。
- `s.tune(doc, rev, **values)` 可调整已有方案。`source='warp_diff'` 用于查看自主修形引起的变化。对比无损像素时选 PNG。保护核心只约束该方案的几何形变，冻结所有编辑的 RGB 可用 protect 操作。

[使用说明](README.md) · [本机测量与复测](VALIDATION.md)

## 双向请求与面板

- 收到 Latent Forge 右侧面板的修图通知后，立即用 `pc_next_event(key=请求ID, thread=当前对话ID)` 领取。没有 MCP 时，在项目的虚拟环境中调用 `Studio().next_event(key=请求ID)`。只取本次通知中的 ID，返回为空时停止，不扫描旧请求，不重复打开面板。
- 先看目标照片，结合人物序号和所选区域设计调整。优先遵循用户补充文字。逐项读取 `portrait` 的分组、名称、方向和强度（取 `value` 绝对值，零值跳过），左右以画面为准。仅在数组为空时参考旧 `preset`。人像预设只表达意图，禁止调用原生 `op="preset"` 或在失败时回退到本地预设。用 `pc_apply_event` 或 `Studio.apply_event` 在原始版本一次提交编辑与回执。失败用 `pc_finish_event` 或 `Studio.finish` 返回原因。长任务记得续租，已取消或过期时停止。不得公开租约。
- 人像请求应随实际调整一起交付可微调的方案。用 `apply_event(event, {"op":"design","plan":plan,"panel":markup}, receipt)` 提交已启用且设置实际 `value` 的几何方案。混合调整可用 `op="edit"` 在 `patch` 中一并传入 `warp`、`tone` 和 `panel` 等需要的字段。先单独写照片会使原请求过期。
- 需要生成面板时委派给 panel_designer。只转交包含可用参数的摘要 brief，主代理负责设计和提交实际修图方案。单独请求布局时，服务另起临时 Codex 进程。面板变化通过 panelRev 跟踪，单独发布面板不增加照片版本。
- 使用已有字段组合交互画布。新算法可先发布新通道，随后调整面板。示例和协议见 [docs/bridge.md](docs/bridge.md)。
