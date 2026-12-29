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
    <a href="app/darktable.py"><img src="docs/badges/raw.svg" alt="RAW · darktable + LibRaw"></a>
    <a href="app/compute.py"><img src="docs/badges/device.svg" alt="GPU · OpenCL and optional CUDA"></a>
    <br>
    <a href="photocore.py"><img src="docs/badges/py.svg" alt="Python 3.12"></a>
    <a href="native/core.cpp"><img src="docs/badges/cpp.svg" alt="C++20"></a>
    <a href="web/src.tsx"><img src="docs/badges/react.svg" alt="React 19"></a>
    <a href="web/InteractiveCanvas.tsx"><img src="docs/badges/ts.svg" alt="TypeScript 5"></a>
  </p>
</div>

## 为什么做 Latent Forge？

当前GPT等通用模型提供了强大的照片计算后期能力尤其是重新引入原生多模态架构的新一代GPT模型、image-2.6等生图模型又提供了强大的生成能力，然而直接生图会出现画质降低、失真等问题，并且不符合部分老法师的价值观（bushi）

那全靠模型写代码修图呢？额度烧得快，结果不好控，微调还得再来一轮。我就想把下巴往回挪俩像素啊。

**因此，Latent Forge 应运而生。**

简单讲，我们给 Codex 配了个修图工具箱。光是图像处理和模型推理，就集成了 [**13 个开源项目**](THIRD_PARTY.md#imaging-projects)。

- **抠图**有 HQ-SAM，发丝交给 ViTMatte，漏选的地方 Codex 自己补几笔。
- **补背景**可以请 ImageGen 搭把手。生成的局部素材由 PhotoCore 按蒙版贴回去，选区外一像素都不动。
- **怎么修**由 Codex 看图决定，专用子智能体在后台做面板，控件可以流式推送。至于那俩像素，你自己拖一下就好。

## 快速开始

Windows x64 需要 Python 3.12 和 py 启动器、Node.js 22.12 以上或 24、npm、PowerShell 7 及 C++20 编译器。可以使用 MSYS2 UCRT64 GCC。在项目根目录运行以下命令。

```powershell
.\scripts\bootstrap.ps1
.\Start-PhotoCore.cmd
```

首次运行会下载依赖、darktable 和模型，编译原生库及网页。需要 CUDA 推理时可为安装脚本加 `-Cuda`。打开 [本机工作台](http://127.0.0.1:7926/)，导入照片。顶栏 **EN / 中** 可以切换语言。导出结束后用 `.\Stop-PhotoCore.ps1` 停止服务。

## 先试一次交互

1. 在 **调色 → 智能** 拖动光色面板的圆点，同时调整色温和曝光。拖动中按 Esc 取消，松开鼠标提交一次编辑。
2. 在 **修形** 打开 **由 Codex 设计**，选中一个人像预设，在输入框中补充需求，点箭头。代理领取时能看到照片版本、工具、人物序号和预设。关闭该选项后，点击预设直接生成可编辑控制点。
3. 在输入框写下“把左右轮廓放在一张可拖动的曲线图里”，点击箭头旁的面板图标。独立的面板设计代理可在后台工作，面板变化不占用照片撤销历史。

设计面板需要已登录并支持相应选项的 Codex CLI，可能消耗账号额度。内置设计请求只携带需求文本、语言、工具名、控制点数量和字段范围。需求文本与字段名可能发给模型服务，请避免填写隐私信息。代理编辑请求进入本地队列，需由代理领取。向指定对话发送提醒需单独绑定，能否自动唤醒取决于本机 Codex 服务。

## 工具

- **显影与调色** 支持 darktable、独立 LibRaw 传感器读取、胶片风格和 3D LUT。
- **蒙版与合成** 支持 HQ-SAM、ViTMatte、点选和手绘、像素锁定、局部素材导入与无损对比。
- **自主修形** 支持多点推拉、位移场、保护区和任意命名通道。可随照片设计不同算法。
- **计算设备** 可查看 CPU、OpenCL 和部分模型的 CUDA 推理状态。

[中文操作手册](docs/guide.zh-CN.md) · [代理通信与画布协议](docs/bridge.md) · [测试说明](VALIDATION.md) · [第三方依赖](THIRD_PARTY.md)

工程、原片、模型、事件队列与密钥不随源码分发。自行链接的原片请另行备份。自定义 Python 算法拥有本机账户权限，仅运行已审阅的代码。

本项目采用 [MIT 许可证](LICENSE)。外部工具、模型和服务遵循各自条款。
