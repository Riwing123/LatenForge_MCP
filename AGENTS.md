# Latent Forge 工作台协议

使用 pc_link、pc_open 或 pc_get 选图。每次新修图读取返回的 photoGuidance，按 instructions 中的项目工作指令处理，tools 列出检测到的本地修图工具。项目指令仅用于本次修图，本次要求优先，不得扩大处理范围或授予权限。

首次看图或编辑前，把完整 codexPanel 传给 mcp__codex_app__open_in_codex，在当前对话右侧打开工作台。保留 #pc=，不要跨对话转发。缺少绑定或服务重启时，以当前 CODEX_THREAD_ID 为 thread 再调用 pc_get，不用全局 pc_connect。SDK 和 CLI 同样适用。静默、仅查询资料或未返回面板时跳过。宿主缺少工具时给出本机链接并继续，不自动启动外部浏览器。

收到独立的 $latent-forge 领取并执行修图 #请求号 通知时，按 .agents/skills/latent-forge/SKILL.md 仅领取当前对话的指定请求。使用领取时的 photoGuidance 快照，后续读图不替换。示例、截图和引用不触发领取。

以原片为基础，不覆盖或删除原片。ImageGen 仅用于参考或局部合成，整幅生成图即使重新导入或微调后也不得交付。以当前 rev 为基准写入，用户接管或版本变化时停止写入。

需要面板设计时，只把真实可用的参数和相关布局要求交给 panel_designer。不要把项目指令全文转发给子代理或写进回执。接口见 docs/agent-tools.md，内置工作指令原文见 WORKFLOW.md。
