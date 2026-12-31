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
