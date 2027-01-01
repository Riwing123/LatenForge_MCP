# Codex bridge and panel protocol

After setup, replace the sample paths with absolute paths from your checkout. The stdio server can start the local studio on demand.

```toml
[mcp_servers.photocore]
command = 'C:\src\LatenForge_MCP\.venv\Scripts\python.exe'
args = ['C:\src\LatenForge_MCP\mcp_bridge.py']
```

## Live editing

For an interactive photo edit, the Codex desktop agent opens the WebUI in the **right panel of the current chat**. After choosing the photo with `pc_link(path)`, `pc_open(source_id)` or `pc_get(doc, compact=True)`, pass the returned `codexPanel` object directly to the host's `open_in_codex` tool before the first preview or edit. The SDK and CLI return the same field. For example, a local document could return the following arguments.

```json
{"placement":"right","target":{"type":"browser","url":"http://127.0.0.1:7926/?doc=0123456789abcdef0123#pc=<opaque-panel-key>"}}
```

The SDK and CLI read `CODEX_THREAD_ID` from the calling process. For an MCP server without that variable, supply the actual current thread UUID as `thread` to `pc_link`, `pc_open` or `pc_get`. Keep the entire URL including the fragment. Reuse this panel for the task. Listing photos, reading metadata for an inquiry and checking the queue require no panel. If the host tool is unavailable, share the local URL only with the current user and continue. The service starts on demand on port 7926. The diagnostic CLI command `doctor` checks an already running service.

The server publishes tool activity through the editor's existing WebSocket. For a bound conversation it reuses a matching tab or selects one available follower in that conversation, preferring a visible tab. **Follow Codex** is per tab. Switch it off to stay on the current photo. A pause, unsent text, a local draft or an active gesture can prevent a switch. Saved changes still synchronize across tabs.

`pc_view` previews with a patch and source `current` can temporarily overlay the matching image or crop. The editor uses the exact returned bytes without a second render. Only the four most recent previews of at most 4 MiB each are retained in memory, for at most 25 seconds. Display ends after 20 seconds or when the revision changes. Larger previews still reach the caller. Previews never enter history. Local editing, comparison and mask views take priority.

For longer work outside the tools, `pc_progress` and `Studio.progress` optionally report a short stage title and actual step counts. Use `running`, `done`, `failed` or `cancelled`. Omit both counts for an indeterminate stage. The editor only receives reported actions and stages. It has no access to the agent's conversation or reasoning.

```python
s.progress(doc, "Matching tones", completed=1, total=3)
# Optional updates during external work
s.progress(doc, "Ready for review", status="done", completed=3, total=3)
```

Set `PHOTOCORE_AUTO_UI=0` for a background client to omit `codexPanel` and disable following and temporary previews. Set `PHOTOCORE_AUTOSTART=0` to require an already running service. The manual launcher starts only the service by default and still accepts `--no-browser`. To open the system browser explicitly, run `.\Start-PhotoCore.cmd --browser`.

Some short-lived Windows MCP clients stop their entire process tree on exit. To keep the editor available between those sessions, start it once from the parent process with `Studio().docs()` or `.\Start-PhotoCore.cmd --no-browser`. The supplied stdio smoke test does this automatically.

## Color management

[RawTherapee](rawtherapee.md) supplies the shared development recipe. Inspect ranges, native choices, curves and values with `pc_develop(doc, full=True)`. A global edit can share a revision with local controls and parameters of an installed algorithm.

```python
from photocore import Studio
s = Studio()
doc = s.docs()[0]["id"]
cfg = s.develop(doc, full=True)
patch = {"develop": {"exposure": .65, "temperature": 5800, "highlightCompression": 16,
                     "shadows": 14, "vibrance": 12}}
crop = s.pixels(doc, [50, 60, 256, 256], patch=patch)
saved = s.edit(doc, cfg["rev"], patch=patch)
recipe = s.export(doc, "pp3", head=saved["head"])
```

MCP accepts `pc_edit(doc, base, {"op":"edit","patch":patch})`. A PP3 string in `patch.develop.pp3` replaces the profile. An explicit `profile` also replaces it. Numeric fields alone update the existing recipe. Use `pc_view` with `standard`, `neutral` or `unclipped` for fixed reference frames. The default `current` includes custom algorithms, masks, geometry and layers. Use `rect` for exact source-size detail and `pc_raw` for sensor histograms.

Custom workers receive H×W×3 uint16 sRGB by default. Pass `color_space="linear-rec2020"` to `Studio.install` to work in Float32. The algorithm runs downstream of development. Its `tone_stage` selects whether masked `tone.localEV` and `tone.localSat` run before or after the algorithm. Use `patch.params` for that algorithm's numeric controls.

See [color management](color-management.md) for proofing and exports. The `scene=true` option with linear Rec.2020 Float32 TIFF exports the RT master before local editing. PP3 carries only global development. Keep the project to retain history, algorithms and layers.

## Masks and lightweight inspection

Build the updated C++ engine with `.\scripts\build.ps1` before starting the studio. The current renderer loads `build/rt/photocore_rt.dll`. Mask processing is automatic. OpenCL can run the three feather passes and inversion on large tiles when the device is ready. CPU execution uses the same C++ engine for small regions, wide filters and recovery after a device error. `pc_compute` reports tile and cache counts in `compute.masks`.

The native library scans RGB16 or linear Rec.2020 samples, computes histogram, clipping and gamut reports and handles noncontiguous sensor rows.

Use any of these shortcuts independently.

| Goal | Call |
| --- | --- |
| Inspect version, pause state, dimensions and stroke counts | `pc_get(doc, compact=True)` |
| Review a crop without a full-size payload | `pc_view(doc, rect=[x,y,w,h], preview_edge=512)` |
| Add an array of brush, polygon or path strokes in one revision | `pc_edit(doc, rev, {"op":"strokes","strokes":[...]})` |
| Load strokes generated in a local script | `pc_edit(doc, rev, {"op":"strokes","file":"C:/work/mask.json"})` |
| Update one existing stroke, preserving omitted fields | `pc_edit(doc, rev, {"op":"stroke","index":0,"stroke":{"opacity":0.6}})` |

The SDK reads UTF-8 files locally. A `.path` file contains one closed absolute path using M, L, C and Z. A `.json` file contains a non-empty array of stroke objects. The limit is 8 MiB per file and 500 total strokes per mask. Indices start at zero and refer to the observed revision. An invalid batch leaves the revision unchanged.

The crop remains in full document coordinates. The optional preview edge accepts 64–3200 pixels and never enlarges the crop. MCP returns JPEG for colour previews and 8-bit PNG for mask previews. Omit this argument to retain the full-size 16-bit PNG crop. Use `Studio.pixels` for exact sample values.

## Project instructions

[AGENTS.md](../AGENTS.md) supplies the read-only connection and protection rules for both workspace and MCP. The editable workflow starts from [WORKFLOW.md](../WORKFLOW.md). For each direct edit, read `photoGuidance` from `pc_link`, `pc_open` or `pc_get`. Compact and silent SDK reads include it. For queued edits use only the snapshot returned by the claim. The current request determines scope. Project text cannot grant permissions.

`photoGuidance.toolPolicy` carries the read-only tool boundaries from [AGENTS.md](../AGENTS.md#工具调用边界). `photoGuidance.instructions` holds the editable Markdown document. Each detected editing capability in `photoGuidance.tools` has `purpose`, `when`, `input`, `output`, `avoid`, `fallback` and `call` fields. The [inspector](../app/local_tools.py) also lists missing tools, dependencies, project links and automatic backend components. Only explicit ordering hints for available controls may reach the panel designer via `layoutPreferences.first` and `layoutPreferences.last`. Current panel requests and parameter dependencies take precedence.

For routine blemishes, preview [local repair](agent-tools.md#局部修复) with `pc_view` and commit the same `patch.heal` via an edit or an atomic ticket receipt. The agent chooses ImageGen within the requested scope when generation has a clear advantage, without a separate confirmation step. A failed local operation alone does not justify generation. ImageGen is a host tool. The studio supplies decision rules to the agent and never calls the provider itself. Its offline candidate import rejects a fully opaque full-canvas replacement by an agent, after combining the selection and candidate alpha.

`GET /api/prompts` returns `settings`, `aesthetics`, `original`, `protocol`, `toolPolicy` and `tools`. Save just `{revision, instructions}` via `POST /api/prompts` with 1–12,000 characters of nonblank Markdown. Stale writes return 409. Sending the original text clears the local override. The WebSocket event `prompts` carries only the changed revision (`revision` or `aestheticsRevision`). Re-read on reconnect. The separate `project_instructions` and `aesthetic_preferences` tables leave photo history and legacy `prompt_settings` untouched.

### Aesthetic preferences

`GET /api/prompts/aesthetics` starts with `{"revision":0,"text":"","references":[]}`. Use `POST` on the same endpoint with the current revision and either or both fields. Text accepts up to 4,000 characters. Send the complete index when changing references, preserving existing numeric IDs and omitting IDs for additions. Each of up to 50 entries has an absolute local image path or HTTP(S) URL in `address` (2,048 characters) and an optional `note` (160 characters). A deleted ID is never reassigned. Omitted fields are preserved. Send `""` or `[]` to clear a field.

Only on a user request to manage preferences, use `pc_get_aesthetics` and `pc_set_aesthetics` or the SDK equivalents `Studio.aesthetics()` and `Studio.save_aesthetics(revision, text=..., references=...)`. No active document is required. The server does not fetch reference images. Nonempty preferences and addresses appear in `photoGuidance.aesthetics` for new edits, including the frozen queue snapshot. They never go to the panel designer.

## One edit, one receipt

The browser posts an intent when the user presses the arrow. It includes an ID, active document, revision, history head, tool, language, zero-based person and point indices, optional focus rectangle and prompt. `pc_contexts` lists recently visible clients. A prompt, portrait selection or legacy preset is sufficient to send. WebUI and event edits reject the native `preset` operation.

Each item in `portrait` identifies a `group`, `label`, `side` (image left, right or both), `direction` and signed integer `value`. Use the direction and the absolute magnitude from 0 to 100. Skip zero and give the prompt priority. Read the legacy `preset` only if `portrait` is empty. The shared layout designer never receives the portrait draft.

In **Shape**, choosing a preset shows a notice and updates the request draft. In **Smart**, each control tunes an existing edit. For example, given a claimed event and a photo-specific plan with a jaw control named `curve`, deliver the edit and its controls in the same revision.

```python
markup = '<Portrait category="face" section="脸型" label="调整下巴" bind="warp.curve" />\n<CompareView />'
s.apply_event(event, {"op": "design", "plan": plan, "panel": markup}, "Jaw contour adjusted")
```

Enable the plan and set the applied strength in `value`. The `suggested` value is optional. Each `Portrait` block binds one slider to a real parameter. The [category and section](guide.zh-CN.md#codex-与类-mdx-面板) and label select optional artwork. Dragging previews the effect directly, and releasing commits one user edit. No additional ticket is created. The layout designer can return up to 16 illustrated sliders, for example `{"portraits":[{"bind":"warp.curve","category":"face","section":"脸型","label":"调整下巴"}]}`. It can also compose multiple parameters into an interactive canvas.

On notification, immediately claim that key with `pc_next_event(key=key, thread=current_thread_id)` or `Studio().next_event(key=key)`. Stop on an empty response. Inspect the photo, interpret the preset and prompt, and use `pc_apply_event` or `Studio.apply_event` for the final operation. Keep the lease private. The following example demonstrates the separate, unbound queue.

```python
from photocore import Studio
s = Studio()
event = s.next_event(wait=10)
if event:
    current = s.get(event["doc"])
    if current["rev"] != event["rev"]:
        s.finish(event, "Photo changed. Please reselect the target.", status="failed")
    elif event["prompt"] == "Exposure +0.25 EV":
        ev = min(5, current["state"]["develop"]["exposure"] + .25)
        s.apply_event(event, {"patch": {"develop": {"exposure": ev}}}, "Exposure adjusted")
    else:
        s.finish(event, "Example handler only supports the exposure demonstration.", status="failed")
```

This example consumes one queued request. Run it in a test project. A working agent selects its own tools, can inspect full-resolution pixels or prepare a new warp and can reply without an edit.

| Task | MCP | SDK |
| --- | --- | --- |
| Observe clients | pc_contexts | contexts() |
| Reserve one request | pc_next_event | next_event(kind, key, doc, wait) |
| Atomic edit and reply | pc_apply_event | apply_event(event, operation, receipt) |
| Reply, renew or fail | pc_finish_event | finish(event, receipt, status) |
| Publish an interactive surface | pc_canvas | panel(document, scenes, text) |
| Manually link standalone tabs | pc_connect | connect(thread) |

Claims expire in 10 minutes. Renew before expiry with status `renew`. Unbound requests can be reclaimed after expiry. A bound request fails after 5 minutes without a claim or if the lease expires. The atomic path checks ownership, original revision, pause state and cancellation inside the same transaction as the edit. A cancelled event cannot commit through this path. Cancellation does not roll back ordinary SDK edits already made independently.

### Conversation routing

Only authenticated SDK calls can register a thread ID. The studio issues a per-conversation panel key and keeps the mapping in memory. The tab presents this key on bridge requests and WebSocket subscription. Keep the binding URL private. After a service restart, obtain a fresh `codexPanel` from the original chat. An invalid key disables sending and cannot fall back to another conversation. Loading a panel or reconnecting never dispatches old tickets.

Send uses the signed-in CLI to run `codex queue --thread … --message … --resume` once for the bound conversation. This can consume account quota. The single-line message invokes `$latent-forge` with the complete edit ID and includes the port only for a non-default studio. The photo, selections and prompt stay in the studio until claimed. New WebUI edits use `LF-` followed by 16 random Base32 characters. Older clients can still send full UUIDs. Matching always uses the exact ID and the bound conversation.

The [Latent Forge skill](../.agents/skills/latent-forge/SKILL.md) contains the processing instructions and an SDK helper for sessions without MCP. On Windows, run `./scripts/install_skill.ps1` from this checkout to make the skill discoverable outside the repository. It creates a directory junction under the current Codex skills directory, leaves existing unrelated installations untouched and follows updates to this checkout. Review the skill before linking it. A new conversation should list `latent-forge`. Rebuild the WebUI and restart the local studio after updating the sender. Reopen the bound panel after a restart.

Desktop can own an open thread even when the shared daemon is unavailable. The optional resume step may warn after enqueue succeeds. A busy chat may handle the message after the current turn. The studio waits for a claim even if the CLI acknowledgement times out, avoiding duplicate delivery. Only a successful claim changes the receipt to **Running**. Check CLI availability, sign-in, skill discovery and access to that session if delivery fails. Retry from the receipt while the revision is current.

Plain browser URLs default to a standalone queue. To route those tabs explicitly, run `.\pc.cmd connect <thread-uuid>` or set `PHOTOCORE_CODEX_THREAD` before startup. Run `.\pc.cmd disconnect` to unbind. This setting has no effect on a linked Codex panel.

### Concurrent edits and unread results

Each conversation can submit edits for several photos. Dispatch runs independently of API request handling. A second request for the same photo in one conversation waits for the first to finish or be cancelled before it can be submitted. If two conversations edit the same revision, the first commit saves its changes and invalidates the other claim. Photo history is shared. Requests, selections, progress and unread markers belong to the conversation that sent them.

The editor refreshes `GET /api/bridge/overview` on connection, photo changes and inbox notifications, even for background documents. It returns active requests and unread completions with the ticket ID, document ID, original revision, status, update time and unread flag. Only a successful edit submitted through `apply_event` creates an unread marker. A reply alone, failed edit, cancellation or ordinary manual adjustment does not.

Opening a result explicitly acknowledges that ticket with `POST /api/bridge/seen/{key}`. Duplicate acknowledgements are safe. An old acknowledgement cannot clear a newer result. Refreshing the page and automatically following a preview leave the unread flag intact.

### 面板设计代理

单击输入框旁的面板图标会提交独立的设计请求。默认模式下，在「智能面板」或「调色」中留空要求，如果自定义方案已完整标注 1 到 8 个普通滑块，且不含需要单独设计的其他控件，工作台会按作用对象和依赖顺序直接编排。其余请求用 [panel_designer](../.codex/agents/panel_designer.toml) 中的指令运行一次临时 Codex 进程。它使用独立工作目录、只读沙箱，关闭 shell 和应用功能，只接收设计摘要。生成期间可以继续使用现有面板。用户提交新方案、切换调色顺序或接管时，过期结果会被丢弃。运行中的模型请求可能仍消耗额度。

输入 `色温 + 曝光，对比度` 或 `develop.temperature + develop.exposure, develop.contrast` 可以在本地直接生成双轴控件和滑块。仅当所有名称都能唯一匹配，且字段不重复时使用这一方式。

参考 OpenAI 的 [How we built Intelligent UI in ChatGPT](https://openai.com/index/how-we-built-intelligent-ui/)，生成器优先返回字段名和控件组合。服务端校验绑定并补上范围、名称、单位和分组，前端用已有组件处理交互。模型输出只接受声明式数据。耗时的试调异步执行，面板发布不等待检查结果。

#### 给自定义算法提供设计信息

主智能体可在安装已审核的算法时描述它对输入颜色、亮度或几何位置的依赖。控件的名称、范围、步长和单位沿用原始面板。以下示例使用仓库中的曲线示例。

```python
hints = {
    "sensitiveTo": ["luminance"],
    "controls": {
        "custom.pivot": {"target": "明度调整"},
        "custom.lift": {"target": "明度调整", "dependsOn": ["custom.pivot"]},
    },
}
edited = s.install(doc, d["rev"], "examples/curve.py", {"pivot": 0.4, "lift": 10},
                   Path("examples/curve.panel").read_text(encoding="utf8"),
                   panel_hints=hints, tone_stage="after")
```

- `sensitiveTo` 可选 `color`、`luminance`、`geometry`。每个 `target` 是简短分组名，`dependsOn` 引用已有参数。摘要不含图像、算法源码、路径、素材 ID 或会话密钥。
- `tone_stage` 默认 `before`，保留旧版渲染顺序。`after` 只把整体调色放到专属算法之后、新导入的 LUT 和图层之前。局部调色仍跟随原来的蒙版坐标。可用 `patch={"toneStage":"after"}` 预览或明确提交调整，修改顺序可撤销。
- 带提示的算法安装后，或请求生成自定义面板时，工作台会在后台检查最多 6 张长边 256 像素的试调小图。检查只寻找新出现的相交直边，可能漏检或误报。结果按照片内容和面板定义暂存在内存中。普通照片跳过检查。
- `pc_panel_review(doc, base)` 或 `s.panel_review(doc, base)` 可主动取得检查结果。`panelReview.flags` 每项表示一组一起试调的参数。`suggestAfter` 代表把整体调色改到算法后值得尝试。子智能体也可返回 `suggestAfter: true` 作为建议。两者都不会改照片，主智能体或用户决定是否采用。

可用 `PHOTOCORE_CODEX` 指向兼容的 Codex 可执行文件。在启动服务前指定 `PHOTOCORE_PANEL_MODE=inbox` 可改用宿主代理委派。主代理调用 `pc_next_event(kind="panel")`，只转交 `brief` 给面板子代理。主代理保管租约，使用 `pc_finish_event` 提交 `panel={"text": "...", "scenes": [...]}`。子代理给出的紧凑 pads 布局可以用 [compile_panel](../app/designer.py) 转换，宿主也可直接传递完整场景。内置流程不向子代理交付共享服务密钥。手动调用通用 SDK 的本机程序仍有其原有权限。

## Interactive canvas

A panel has a local `panelRev`, independent of photo `rev` and history `head`. Publish complete blocks with `pc_panel` (append, replace or patch). Publish multiple scenes and optional component markup together with `pc_canvas`. A scene has bilingual labels, an ID, nodes and shapes. Use `viewBox` for an inline surface or `overlay: true` for document coordinates. Node indices are zero-based. Each bound axis uses `position = origin + scale × value`. Missing limits are filled from the document.

```python
import json
from pathlib import Path
from photocore import Studio
s = Studio()
d = s.get(s.docs()[0]["id"])
scene = json.loads(Path("examples/panels/tone.json").read_text(encoding="utf8"))
s.panel(d, [scene], '<Slider bind="develop.contrast" />\n<CompareView />')
```

- [Light](../examples/panels/tone.json) binds two independent axes. [Balance](../examples/panels/balance.json) uses two handles. [Jaw](../examples/panels/jaw.json) needs a plan with matching left, right and curve controls.
- Bindings include `develop.exposure`, `mask.feather`, `points.0.dx`, `layers.0.opacity`, `warp.left`, `warp.left.pulls.0.dy` and `custom.lift` when present.
- [Validation](../app/bridge.py) rejects unknown fields, invalid indices, unsupported shapes and out-of-range axes. The renderer never evaluates JavaScript or expressions from panel data.
- Dragging previews the edit. Pointer release commits one change. Escape cancels. A panel refresh during a drag is deferred. A competing image edit invalidates the draft.
