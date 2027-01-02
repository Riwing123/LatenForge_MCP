# 单图调色的原生预览

Codex 可独立选择每张照片的选区、控制轴、特征及算法。可分解为固定特征和可调参数的颜色变换适合使用这个接口。全局优化、生成式操作、无界邻域和依赖全尺寸上下文的算法可以继续只实现 `render(image, params)`。没有通用的 Python 到 GPU 自动翻译。

## 用法

完整可运行的样例在 [examples/native_color.py](../examples/native_color.py)。样例的 `amount` 只是一个局部对比度控件。按实际照片决定参数和面板。

```python
from photocore import ROOT, Studio
s = Studio()
d = s.get(doc)
# 使用已读取且仍有效的当前版本。保留本次已有的面板和调整。
result = s.install(doc, d['rev'], ROOT/'examples/native_color.py',
                   {'amount': 25}, '<Slider bind="custom.amount" />',
                   native_preview={'halo': 4, 'thumbnail': [160, 100]})
```

已安装的旧算法也可以在本机为其内容哈希绑定独立的预览实现，无需改照片和项目历史。预览文件是受信任的 Python 模块，提供自己的 `native_effect`。要保证它与原有参数、颜色空间、遮罩和输出相符。绑定适用于该计算机上使用同一算法版本的照片。与照片有关的特定参数应从输入推导，不能跨图复用。

```python
digest = d['state']['custom']['hash']
s.accelerate(digest, reviewed_preview_path, halo=24, thumbnail=[360, 240])
# 如需撤销已有本机绑定，可调用 s.accelerate(digest, None)
```

两种方式均执行本地代码，只有经过审查的文件才适用。工作进程隔离故障，拥有普通用户权限。安装入口在本机 SDK，HTTP 预览请求不接受代码或文件路径。独立预览保存在本机 `.runtime/trusted/native` 中，不随工程分发。新算法内置的实现优先。源算法变更后需要重新核对。工作台重新获取文档后可以看到 `nativePreview` 是否可用。

## 计算契约

1. `render(image, params)` 仍负责正式导出、SDK 原始像素检查、校样和预览失败时的回退。处理 sRGB 的像素类型是三通道 uint16，线性 Rec.2020 是三通道 float32。后者要保留负值和超过 1 的高光。
2. `native_effect['params']` 是全部自定义参数名的有序序列，按此顺序传给 `pc_apply`。支持 1 至 128 个数值。图块缓存只保存不依赖这些参数的中间特征。依赖滑杆的阈值和混合应放在第二步计算。
3. 可选 `prepare(block, roi, geometry, thumbnail)` 用于高斯卷积、局部统计等邻域计算。输入是带外扩区的 RGB 图块。`roi` 为从图块中取出中心有效区的两个切片。`geometry=(x,y,width,height)` 包含中心有效区在整幅图的左上坐标和整幅图尺寸。返回中心区 H×W×K、1 至 64 通道的 float32 特征数组。未提供时，辅助输入为零。外扩区在实际图像边界截断，`halo` 取 0 至 128，需覆盖算子实际支持半径。可选 `thumbnail` 是对整幅输入做面积缩放的缩略图，宽、高各为 1 至 1024。未请求时传 None。避免用局部均值代替整幅统计。
4. `program` 使用 C++17 和 OpenCL C 1.2 都接受的标量函数。用 `PC_FN`、`PC_GLOBAL` 和 `pixel_t` 声明函数及输入。签名见样例。`pc_prepare` 按像素读取 RGB、辅助特征和全图坐标，写满声明的 1 至 64 个 float 特征。`pc_apply` 根据特征和控件输出 RGB。使用单精度常量、显式限幅和舍入，避免数组越界、无效浮点和原地改写输入。
5. 预览优先在 GPU 执行两个内核，保留显存中的中间特征。OpenCL 不可用时，工作进程用本机 g++ 或 clang++ 编译 [C++ 实现](../native/effect.cpp)，有 OpenMP 时并行处理。两者都不可用则返回原始渲染路径。设置 `PHOTOCORE_DEVICE=cpu` 可在新工作进程中验证 C++。用 `s.request('doctor')['custom'].get('native', [])` 查看各工作进程的 backend、prepared、hits、cachedMiB、lastMs 与 fallback。lastMs 不包括 IPC、初始化或浏览器绘制。

## 对照检查

- 改变单个参数、多个参数和正负端点，检查输入变化会使缓存失效，单纯改变强度时命中准备好的特征。全局图像统计跟随输入更新。
- 用同一底图、同一分辨率运行原函数，比较跨 384 像素分块边界、四角及重叠区域的结果。比较全图导出时不要拿缩略图上采样作基准。
- 检查带额外几何变形、上游局部调色、早期 LUT 等组合。无法安全切块时保留原有路径。超出缓存预算的内容按最近使用情况淘汰。
- 运行 `python -m pytest -q tests/test_custom.py`。在有 OpenCL GPU 的验证环境设置 `PHOTOCORE_REQUIRE_GPU=1`，防止自动回退被误判为 GPU 成功。
