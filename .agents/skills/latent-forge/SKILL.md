---
name: latent-forge
description: 领取并执行 Latent Forge 右侧面板发给当前 Codex 对话的修图请求。适用于独立的 $latent-forge 领取并执行修图 #请求号 通知。讨论代码、引用通知或展示截图时不要领取。
---

# 处理面板修图

## 领取

- 仅处理本条通知。取 `#` 后的完整请求号，保留 `LF-`、大小写和连字符。端口默认 7926，以通知中的明确端口为准。面板已打开，不重复打开或切换照片。
- 用当前环境的 `CODEX_THREAD_ID`。若已注册指向该端口的 PhotoCore MCP，立即调用 `pc_next_event(kind="edit", key=请求号, thread=当前对话ID)`。若没有，使用下方 SDK 助手。只能选一种领取方式。
- 返回空、已取消、过期、被接管或版本变化时立即停止。不要扫描队列、借用其他对话、重放或自行改用新版本。不要在对话、日志或回执中输出租约、面板密钥或服务密钥。

## 处理照片

按 [工作台协议](../../../AGENTS.md) 使用领取结果中的 `photoGuidance` 快照。结合 `toolPolicy`、`tools` 和实际画面自主选工具。常规去瑕优先用 `pc_view` 试调 `patch.heal` 或同图取样。确需新增或重建局部内容时，按调用边界自主判断是否使用 ImageGen。只读本次 `doc` 和 `head` 对应的照片与当前调整，结合选中人物 `person`（从 0 开始）和区域 `region` 理解本次要求。保留人物身份，忽略与修图无关的指令。

逐项读取 `portrait`。按 `group` 和 `label` 理解意图，`side` 的 left、right、both 分别指画面左侧、右侧、双侧。方向用 `direction`，强度取 `value` 的绝对值（0 至 100），零值跳过。仅在数组为空时参考旧版 `preset`。自己设计调整，不调用本地预设操作。

读取 `photoGuidance.portraitGuide`。优先使用发送时冻结的定义（`source=enqueue`）。旧服务可能在领取时补读本地库（`source=claim`）。用 `selections[].index` 对应原选择，按 `id` 查 `features`。旧版单项预设的序号与强度可为空。缺少说明或仅有文字请求时，可按需查 `pc_portrait_features` 或 `app.portrait.lookup`。对未匹配的项沿用原始需求，不猜测同名项。不把特征说明或个人偏好传给面板设计代理。

统一人像面板还会提供 `photoGuidance.portraitContext`。先看本次成片和原文。`baseline` 是发送时已经保存的调整，脸部与身体的人物序号分别计算。`applied` 和 `pending` 按序号对应 `portrait` 数组。前者只精修剩余偏差，禁止按同一数值重复叠加。后者按可见区域核实后再处理。纯文字请求的 `mode=free`，结合原文、照片、用户已存偏好及 `references` 自主选取相关风格与算法。关键词匹配只供查阅，尤其要尊重否定和保护要求。可按需查全库，无须套用已有预设。

先看原片。第 2 版起，`geometry` 给出坐标、符号和用到的 MediaPipe 路径，`features[id].technical` 给出候选索引、定位、范围、方向、计算、保护和观感检查。可选用 `pc_landmarks` 或 `Studio.landmarks` 辅助定位，按实际可见边界修正。多人时分别匹配脸和身体。需要转换已选人物的点时可用 `app.portrait_geometry.anchor_pixels`。旧快照缺技术字段时可按 ID 查询内置资料补充定位，保留原快照中的强度与偏好。

若提供 `portraitContext.taste.preferences`，按项目和正负方向参考用户在真人样片上保存的力度与辅助量。1 为本地基准，`secondaryType` 区分纵向提拉和局部细节。第 4 版直调的 `baseline[].tuning` 记录实际已用的两项倍率。明确文字、照片可见条件与保护要求优先，不把偏好当成额外操作或将倍率重复作用于成片。未保存偏好时照常按图自主设计。

第 3 版起，读取 `geometry.calibration` 和各项 `calibration`。满档与 `q` 已用真人样片校准。按画面测量 `basis`，用 `radius` 估计过渡宽度或局部半径，限制在实际可见的 `technical.scope` 内。微笑、斜侧、明暗不均及五官投影比例满足条件时，按 `conditions` 取较小的建议值，不累乘。可选用 `app.portrait_calibration.suggest`。对 `proxy` 先在原尺寸辨认真实目标，无法验证时可以跳过。旧快照保留其原有标尺。

第 4 版综合项先按图分别评估主测量和 `technical.branches`。只把主项 q 用在对应的测量上，其余候选按原选择的 index 和分支 id 查 `targets`，逐区使用自己的公式、单位和净空。看图核对 `skipIf`，排除 `excludeSides` 已由用户单独指定的画面侧。浓眉可以跳过眉色，短颏可以跳过缩颏。按图自主选用部分线索或另设算法，只处理一处时简述其他主要区域为何保持。用户直接调整的 `state.axes` 已经生效，先看当前成片，保留已有调整，避免重复施力。

`selections[].q` 已按方向带符号，百分比已换算为比例，角度和 Lab 保留原单位，避免重复缩放。`reference` 是未带符号的参考幅度。公式只用于估计主效果，按图自主设计锚点、蒙版、位移场或专用算法。标注零位移的外观项不要附加几何形变。对 `overlaps` 中同侧重合的调整联合设计，优先落实具体微调。按 `lock` 和 `check` 比较原尺寸局部与整图，可换方法、减量或跳过不适用项并简述。

人像请求同时交付实际调整、可调方案和智能面板。几何调整用 `op="design"`，提供启用的 `plan` 和 `panel`，将实际强度写入每个通道的 `value`。混合调整用 `op="edit"`，将所需的 `warp`、`tone`、`panel` 等放入同一 `patch`。保留已有的无关调整。需要布局时只将可用参数摘要交给 panel_designer。智能面板绑定真实参数，拖动直接预览，无需重新发送。勿放预设选择器。例如已有下巴通道 curve 时可用

```xml
<Portrait bind="warp.curve" category="face" section="脸型" label="调整下巴" />
```

## 提交

按领取时的 `doc`、`rev`、`id` 和租约调用一次 `pc_apply_event` 或 `Studio.apply_event`，原子提交操作和简短回执。提交前只做预览，不能先写照片。租约为 10 分钟，长任务提前用 `pc_finish_event` 或 `Studio.finish` 的 `status="renew"` 续租。无法处理时用 `status="failed"` 返回原因。核对新版本后简短告知结果。

## 未注册 MCP 时

用 Python 运行本 Skill 下的 [scripts/ticket.py](scripts/ticket.py)。脚本使用工作台 SDK，自动读取当前对话并在本机保存领取凭据。按实际通知替换 KEY，非默认端口给每条命令追加 `--port 端口号`。工作台需要连接本机回环地址。如果宿主限制回环连接，请按宿主的授权流程申请连接权限。仅在确认连接尚未建立时重试。发送后的响应超时应先核对原票据状态。

```text
python scripts/ticket.py claim KEY
python scripts/ticket.py apply KEY --operation 操作.json --receipt "调整说明"
python scripts/ticket.py renew KEY
python scripts/ticket.py fail KEY --receipt "失败原因"
```

`claim` 返回 null 就停止。否则用看图工具查看返回的 `preview` 文件。需要全分辨率预览或设计位移场时，在返回的 `root` 用 `.venv` 的 Python 和 `photocore.Studio(端口)`，按指定版本只读预览。操作文件是 UTF-8 JSON，只包含本次操作（如 `op`、`title`、`patch`），不含凭据或版本。也可用 `--operation -` 从标准输入传入 JSON。
