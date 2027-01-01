<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/public/brand-dark.svg">
    <img src="web/public/brand-light.svg" width="206" alt="Latent Forge">
  </picture>
  <h3>A programmable darkroom for coding agents.</h3>
  <p>为编码代理打造的可编程智能暗房。</p>
  <p>
    <a href="README.md#quick-start"><img src="docs/badges/guide.svg" alt="User guide · English"></a>
    &nbsp;
    <a href="README.zh-CN.md"><img src="docs/badges/zh.svg" alt="使用指南 · 简体中文"></a>
  </p>
  <p>
    <a href="LICENSE"><img src="docs/badges/license.svg" alt="License · MIT"></a>
    <a href="docs/bridge.md"><img src="docs/badges/codex.svg" alt="Codex · MCP"></a>
    <a href="app/rawtherapee.py"><img src="docs/badges/raw.svg" alt="RAW · RawTherapee 5.13"></a>
    <a href="app/compute.py"><img src="docs/badges/device.svg" alt="GPU · OpenCL and optional CUDA"></a>
    <br>
    <a href="photocore.py"><img src="docs/badges/py.svg" alt="Python 3.12"></a>
    <a href="native/core.cpp"><img src="docs/badges/cpp.svg" alt="C++20"></a>
    <a href="web/src.tsx"><img src="docs/badges/react.svg" alt="React 19"></a>
    <a href="web/InteractiveCanvas.tsx"><img src="docs/badges/ts.svg" alt="TypeScript 5"></a>
  </p>
</div>

当前，GPT 等通用模型提供了强大的照片后期能力，尤其是重新引入原生多模态架构的新一代 GPT 模型。image-2.6 等生图模型又提供了强大的生成能力。

然而，直接生图会出现**画质降低、失真**等问题，并且不符合部分老法师的价值观（bushi）。完全靠通用模型写代码修图，又会出现**额度浪费、结果不可控、不可微调**等问题。

因此，Latent Forge 应运而生。它不仅仅向编码代理提供开源工具集节省token开支，实现image-gen可控图片输出实现纯代码尚无法解决的复杂图像修改，还向用户提供可微调的本地图片善后而无需重复请求编码代理。并且使用webui面板实现过程预览，脱离AI执行黑箱。

- 我们集成了 HQ-SAM、ViTMatte 等图像分割模型，实现**自动蒙版**。
- 用**RawTherapee 实现 RAW 解码**。向AI提供准确的色彩参考。RAW 解码需要大量的技术积累，方能在美观与还原之间达到平衡，并非本人单枪匹马可以驾驭。
- **局部修复**从周边像素处理痘点、灰尘和细划痕，生成可调透明度、可撤销的修复层。常规清理优先用本地工具。需要新增或重建局部内容时，代理会根据画质收益、失真风险和成本自主判断是否使用 ImageGen。[查看工具调用边界](AGENTS.md#工具调用边界)

我们根据日常修图中 RAW 显影、发丝抠图等需求，选用了这些[开源项目](#开源项目)。当然您可以自行配置添加。

我们提供了类似商业修图软件的多种人像预设。为了避免一两个数轴限死调整框架的自由度，我们把具体调整交给编码代理自动执行。

此外，受 OpenAI Intelligent UI 方案的启发，我们根据实际任务生成单独的**流式面板**，方便用户事后自行微调，无需再次请求编码代理。

Latent Forge 提供可组合的修图工具，**由 Agent 根据照片和需求决定处理方式**。专用 Skill 负责面板请求的领取与交付，不限定修图步骤，不设定固定流程及系统审美约束，**现有的前沿大模型已经具备强大的流程编排，所以我决定放权，当然保留了可选审美流程系统提示词以及本地图片审美索引。**

Latent Forge 使用 PhotoCore 引擎。你可以在本机网页、Codex、Python 和命令行中操作同一份照片工程。**原片独立保存**，每张照片都能拥有自己的控制项和面板。

## 快速开始

Windows x64 需要 Python 3.12 和 py 启动器、Node.js 22.12 以上或 24、npm、PowerShell 7 及 C++20 编译器。可以使用 MSYS2 UCRT64 GCC。在项目根目录运行以下命令。

```powershell
.\scripts\bootstrap.ps1
.\Start-PhotoCore.cmd
```

首次运行会下载依赖、RawTherapee 5.13 和模型，编译原生库及网页。需要 CUDA 推理时，可为安装脚本加 `-Cuda`。

默认创建新的 `data/Studio-RT.pcore`，不迁移旧工程。安装脚本尝试构建常驻预览进程。只安装正式显影链可加 `-CliOnly`。详见[运行环境及测试](docs/rawtherapee.md)。

启动脚本默认只启动服务。可以手动打开[本机工作台](http://127.0.0.1:7926/) 导入照片，或用 `.\Start-PhotoCore.cmd --browser` 主动打开系统浏览器。顶栏 **EN / 中** 可以切换语言。导出结束后，用 `.\Stop-PhotoCore.ps1` 停止服务。

在 Codex 桌面应用中修图时，代理默认在**当前对话右侧**打开工作台，实时显示当前操作和试调预览。关闭输入框旁的**跟随 Codex** 可以固定当前照片。[了解实时预览和静默模式](docs/bridge.md#live-editing)

## 先试一次交互

1. 点击工具栏的 **智能面板**，拖动光色面板的圆点，同时调整色温和曝光。拖动中按 Esc 取消，松开鼠标提交一次编辑。
2. 在 **修形** 选择修脸、嘴型、美肤或美体预设，可以组合多项并补充要求。选中时会提示照片尚未改动。看到 **已绑定当前对话** 后点击发送箭头，Codex 会结合照片定制并执行调整。
3. 回到 **智能面板**，用[本次方案的控件](docs/guide.zh-CN.md#codex-与类-mdx-面板)微调效果。拖动时实时预览，松手保存，无需再次发送。
4. 如果方案中已有左右轮廓参数，可以输入“把左右轮廓放在一张可拖动的曲线图里”，点击箭头旁的**面板图标**。独立的面板设计代理会重新编排已有参数。单独更新布局不占用照片撤销历史。

设计面板需要已登录并支持相应选项的 Codex CLI，可能消耗账号额度。内置设计请求只携带需求文本、语言、工具名、控制点数量以及字段名、标签和范围。这些内容可能发给模型服务，请避免填写隐私信息。

右侧面板自动绑定打开它的对话。若在仓库外的照片工作区使用，请先在项目根目录运行 `.\scripts\install_skill.ps1`，让 Codex 找到 [Latent Forge Skill](.agents/skills/latent-forge/SKILL.md)。发送时对话里只出现一行带请求号的通知。发送修图请求需要已登录的 Codex CLI，可能消耗账号额度。面板显示领取状态和回执，失败时可以重试，不会自动套用本地人像预设。直接在浏览器打开普通地址时，默认只排队。[对话绑定和故障处理](docs/bridge.md#conversation-routing)

支持在多个对话中并发修图。顶部显示当前对话的排队和处理状态。修图成功后，底部图库对应缩略图右上角会出现蓝点，点击照片即可清除。同一张照片的编辑历史在对话间共享，过期请求不会覆盖新版本。

## 工具

- **[系统提示词](docs/guide.zh-CN.md#系统提示词)** 在左侧「提示词」编辑整个工程共用的 [Markdown 工作指令](WORKFLOW.md)，查看[工作台协议](AGENTS.md)和本地开源工具。另有默认留空的「审美偏好」，可以自行填写或请 Codex 代填，按编号引用本地图片或网络例图。保存后从下一次修图生效。
- **[导出为](docs/guide.zh-CN.md#导出为)** 可预览导出效果、调整尺寸与品质，支持 JPEG、PNG、TIFF、WebP 和 8/16 位分层 PSD。可转换并嵌入 ICC，TIFF 还支持 8/16 位 CMYK 和 32 位线性 Rec.2020。
- **[图库管理](docs/guide.zh-CN.md#图库与磁盘)** 可批量移除目录索引、收起和恢复胶卷照片、查看磁盘占用及清理可重建缓存。硬盘原片和编辑历史均保留。
- **[RawTherapee 显影](docs/rawtherapee.md)** 手动调色和 Codex 共用一份 PP3 配方。可对照标准、中性与 Unclipped 参考图，并用 LibRaw 检查原始通道。
- **[色彩管理](docs/color-management.zh-CN.md)** 使用线性 Rec.2020 底图。可检查原尺寸细节、裁切、色域和 Lab 取样，支持 RGB 与 CMYK 软校样。
- **[本地 LUT 库](docs/guide.zh-CN.md#本地-lut-库)** 在 **调色 → 专业** 导入单个 `.cube` 可立即应用。多选文件或导入整个文件夹只会入库。在同一工程内可跨照片搜索、复用和调整强度，移出库后仍保留文件和修图记录。
- **蒙版与合成** 支持 HQ-SAM、ViTMatte、点选和手绘、像素锁定、局部素材导入与无损对比。
- **自主修形** 支持多点推拉、位移场、保护区和任意命名通道。可随照片设计不同算法。
- **计算设备** 可查看 CPU、OpenCL 和部分模型的 CUDA 推理状态。

[中文操作手册](docs/guide.zh-CN.md) · [代理通信与画布协议](docs/bridge.md) · [测试说明](VALIDATION.md) · [第三方依赖](THIRD_PARTY.md)

工程、原片、模型、事件队列与密钥不随源码分发。自行链接的原片请另行备份。自定义 Python 算法拥有本机账户权限，仅运行已审阅的代码。

本项目采用 [MIT 许可证](LICENSE)。外部工具、模型和服务遵循各自条款。

## 开源项目

| 项目 | 在 Latent Forge 中的用途 | 源码仓库 |
| --- | --- | --- |
| Little CMS 2 | 处理 ICC 色彩转换、印刷校样和色差测量。 | [mm2/Little-CMS](https://github.com/mm2/Little-CMS) |
| RawTherapee 5.13 | RAW 显影、全局调色、细节处理和 Lensfun 镜头校正。 | [RawTherapee](https://github.com/RawTherapee/RawTherapee/tree/5.13) |
| LibRaw | 读取传感器原始数据和嵌入缩略图。 | [LibRaw/LibRaw](https://github.com/LibRaw/LibRaw) |
| HQ-SAM | 根据点选或框选的位置分割主体。 | [SysCV/sam-hq](https://github.com/SysCV/sam-hq) |
| ViTMatte | 精细调整发丝等边缘的透明度，保留抠图细节。 | [hustvl/ViTMatte](https://github.com/hustvl/ViTMatte) |
| MediaPipe | 检测面部和身体关键点，分割头发、面部、衣物等区域。 | [google-ai-edge/mediapipe](https://github.com/google-ai-edge/mediapipe) |

模型下载来源、基础库和开发工具详见[第三方软件与资源](THIRD_PARTY.md)。
