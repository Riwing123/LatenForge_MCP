# Latent Forge 与 RawTherapee 5.13

[操作手册](guide.zh-CN.md) · [色彩与校样](color-management.zh-CN.md) · [SDK 与 MCP](bridge.md#color-management) · [复测步骤](../VALIDATION.md)

## 从哪里开始

新工程位于 `data/Studio-RT.pcore`。清单版本为 3。旧目录和原片保持原状，不自动迁移。工程记录原始路径和 SHA-256。要重新显影，需要原片仍可读且内容一致。原片旁的 PP3 不会被自动加载或改写。

RAW 导入使用随 [RawTherapee 5.13](https://www.rawtherapee.com/downloads/5.13/) 分发的 `Standard Film Curve - ISO Low`。这里把它选作可复现的固定起点，不根据题材自动套风格。暗房可改用中感光度、高感光度、自动匹配、中性或 [Unclipped](https://rawpedia.pixls.us/unclipped/)。RGB、灰度或 CMYK 素材先按输入 ICC 和方向规范化。首次全局调整从规范化原始 RGB 数据进入 RT，避免叠加上一次显影。非 RAW 的三种参考视图均显示导入底图。

| 操作 | 作用 |
| --- | --- |
| 暗房的查看参考 | 查看标准、中性或 Unclipped。不会改变历史，也不会带入当前蒙版、修形或算法 |
| 调色与智能面板 | 改动同一份显影参数，松开滑杆后生成正式结果 |
| 切换显影起点或导入 PP3 | 替换整份 RT 配方，可撤销。保留算法、蒙版、图层及修形。镜头几何变化后要复核选区 |
| 导出 PP3 | 保存 RT 返回的[处理配置](https://rawpedia.pixls.us/sidecar_files_-_processing_profiles/)。继续编辑局部处理及历史时保留整个工程 |
| 100% 和导出 | 复用正式底图及后续合成。可用同一版本、位置和目标空间核对结果 |

## 给 Codex 的接口

工具无固定顺序。Codex 可以直接用单图算法，也可以把原生显影、算法参数、图层、修形和智能面板合并到一次版本提交。查看 `pc_develop(doc, full=True)` 获得版本、数值上下限、原生开关和选项、曲线、当前设置及 PP3 文本。`pc_get` 的精简响应也包含 `develop`。`pc_view` 可带试调，默认返回当前正式画面。带 `rect=[x,y,w,h]` 时使用显影画布的原尺寸坐标。传感器采样在原始传感器坐标中，可能与画布方向和有效边界不同。`pc_raw` 的 `histogram` 和 `clipping` 来自 LibRaw 传感器读数。传感器诊断失败时仍允许 RT 显影。

```json
{
  "op": "edit",
  "patch": {
    "develop": {
      "exposure": 0.65,
      "temperature": 5800,
      "highlightCompression": 16,
      "shadows": 14,
      "vibrance": 12
    },
    "panel": "<Slider bind=\"develop.exposure\" label=\"曝光\" />"
  }
}
```

`patch.develop` 只覆盖指定字段，模块联动见 [rt_profile.py](../app/rt_profile.py)。`profile` 与 `pp3` 是互斥的起点。可导入 RT 支持且未在面板列出的原生工具，后续改动保留 RT 写回的字段。仅接受不超过 1 MiB 的 UTF-8 配方，限制外部文件和改变画布尺寸的裁剪、缩放与画框。输出配置统一为 `RTv4_Rec2020`。SDK 也支持 `Studio.import_pp3(doc, rev, path)`。`tone.localEV` 和 `tone.localSat` 仅作用于选区。`toneStage` 指定局部调色与单图算法的前后关系。RT 始终在它们之前。

## 精度和性能

1. [原生渲染](../app/rawtherapee.py) 用独立的 RT 设置目录调用 `rawtherapee-cli -q -O … -t -b32 -Y -p … -c …`，读取 Float32 RGB TIFF 的实际 ICC 和 RT 完整写回的 PP3。检查版本、尺寸、通道和有限数值。镜头校正使用 RT 的 Lensfun 自动匹配，取决于 EXIF 及数据库支持。
2. Little CMS 转到线性 Rec.2020。线性指结果的编码，已应用的相机还原和曲线仍在。工作台同时保留 sRGB16 供显示、视觉工具和 RGB16 算法使用。局部编辑可走 OpenCL 或原生 CPU，宽色域算法可直接接收 Float32。可用 `pc_color` 查看兼容处理和最终输出条件。
3. 工程将正式底图按内容寻址。原片指纹、指定的输入 ICC、版本与配方共同决定复用。正式试调命中时提交无需再次显影。新配方、参考视图与 Codex 的全质量试调均可能产生新底图。每个 4,229 万像素结果的两份像素数据约占 726 MiB。保留历史和高精度试调会增加磁盘使用。
4. 手动拖动的 sRGB 当前视图采用独立的 [StagedImageProcessor](https://github.com/RawTherapee/RawTherapee/blob/5.13/rtengine/rtengine.h) 常驻进程。相同照片与缩放级别复用初始读取。曝光、白平衡、阴影与高光、自然饱和度按变化模块通知 RT，其他变化触发完整更新。网页只保留在途请求与最新待处理草稿。草稿是 8 位显示预览，不参与历史、Codex 试调、局部原尺寸裁片和正式导出。细节可参考[官方预览说明](https://rawpedia.pixls.us/editor/)。
5. 常驻预览空闲两分钟后释放资源。未安装预览进程、正在校样或画布为 P3 时，拖动仅更新数值，松开后交由官方 CLI。进程异常时回退至 CLI，延迟会增加。正式显影失败不会提交历史。通过 `pc_compute` 的 `develop.preview` 查看进程状态、帧数、最近耗时和错误。

## 正在使用旧工作台时

默认端口为 7926。新版启动器检查服务类型，发现旧工作台时会退出。不会主动停止服务或迁移照片。完成旧工作台的编辑和导出后，若要切换，可在项目根目录执行下面两条命令。第一条会停止本仓库旧版工程对应的服务。若当前没有旧服务，直接启动新版即可。

```powershell
.\Stop-PhotoCore.ps1 -Previous
.\Start-PhotoCore.cmd --no-browser
```

新版沿用同一端口。重新连接已有 MCP 客户端可刷新工具列表，使 `pc_develop` 可用。

## Windows 构建

```powershell
.\scripts\bootstrap.ps1
.\Start-PhotoCore.cmd --no-browser
```

安装脚本将官方 CLI、配置、Lensfun 库和 Little CMS 解包到 `.runtime/rawtherapee/app`。`-CliOnly` 跳过常驻进程构建。可独立执行 `.\scripts\rt.ps1` 修复 CLI。工作台的 C++ 库和网页由 `.\scripts\build.ps1` 写入 `build/rt` 和 `web/dist-rt`。

常驻进程用 MSYS2 UCRT64 C/C++ 工具链、pkg-config、CMake 与 Ninja。基础包需有 glib2、libjpeg-turbo、libpng、libtiff、lcms2、zlib、expat、libxml2、freetype、harfbuzz 等。执行 `.\scripts\build_rt_worker.ps1 -LocalPackages` 会验证 [39 个补充包](../scripts/rt-worker-packages.sha256)并解到本地构建目录，验证 RT 源码压缩包，在构建副本中使用[独立预览入口](../native/rt_worker.cc)编译上游 rth-cli 目标。已安装 gtkmm3、fftw、fmt、libraw、exiv2、libiptcdata、lensfun、librsvg 等完整依赖时可省略 `-LocalPackages`。预览与正式发布包的编译器和依赖可能不同。安装脚本不会修改系统包。相关组件见[第三方说明](../THIRD_PARTY.md)。

## 本机验证

三份现有 ARW 测试副本按同一操作显影。应用 +0.65 EV、5800 K、高光压缩 16、阴影 14、自然饱和度 12，同时叠加局部曝光。导出 PP3 后另起官方 CLI，将输出转换到相同线性空间，逐行比较全图。局部编辑后的 256 × 200 原尺寸裁片与带 ICC 的 sRGB 16 位 TIFF 在同一位置逐样本相等。三份原文件哈希保持不变。

| 画布 | 初次导入 | 首次草稿 | 后续两帧 | 正式试调 | 缓存提交 | 回放最大绝对误差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 5312 × 7960 | 15.55 s | 2.32 s | 87 / 69 ms | 15.56 s | 70 ms | 0 |
| 7960 × 5312 | 14.34 s | 2.47 s | 77 / 99 ms | 17.38 s | 69 ms | 0 |
| 3456 × 5176 | 4.54 s | 1.00 s | 51 / 52 ms | 4.70 s | 40 ms | 0.000001252 |

时间是本机单次观测，草稿计时到取得试调数据为止，不含浏览器绘制。测试覆盖同一组 ARW 文件，其他厂商、镜头、显示器与题材仍需实片验证。
