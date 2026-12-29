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

## Why Latent Forge?

> Bring the left jawline in a little more. The right side is perfect. Keep the earring and the light on the face exactly as they are.

Multimodal models like GPT can read a photograph, reason about light and write a custom warp. Generative tools like ImageGen can fill in a background hidden by a passerby. The tricky part is often the second edit, when you ask for “a little more.”

Regenerating the image can soften fine detail, change a face or replace the very light you waited two hours to capture. Codex can work directly on the original pixels, but rebuilding masks, contours and previews from scratch spends model quota and leaves you with few ways to fine-tune the result yourself.

**Latent Forge lets Codex design an edit for one photograph and gives you the controls to refine it.** The PhotoCore engine preserves the original and records reversible edits. The local web editor, Codex, Python and the command line share one project.

The imaging and inference tools alone integrate [**13 open-source projects**](THIRD_PARTY.md#imaging-projects). Choose the ones that fit the photograph.

- **Reuse proven tools.** Develop RAW files with darktable or inspect sensor data with LibRaw. Start a portrait mask with HQ-SAM, refine hair with ViTMatte and let Codex or your own brush correct the remaining edges.
- **Turn an idea into a control.** For the jawline adjustment, Codex can move each side independently and protect the earring. A dedicated panel agent can design a curve in the background. Drag the left handle for a live preview and release it to record one edit. The MDX-like panel can also receive a stream of complete components as work continues.
- **Generate missing content.** To remove a passerby, send a crop and mask to an external tool such as ImageGen. PhotoCore composites the returned candidate locally, preserving pixels outside the mask.

## Quick start

For Windows x64, install Python 3.12 with the Windows launcher, Node.js 22.12+ or 24 with npm, a C++20 compiler such as MSYS2 UCRT64 GCC, and PowerShell 7. Run these commands in PowerShell at the repository root.

```powershell
.\scripts\bootstrap.ps1
.\Start-PhotoCore.cmd
```

Bootstrap downloads dependencies, darktable and model weights and builds the native library and UI. Add `-Cuda` to bootstrap to install the optional CUDA runtime. The editor opens at [127.0.0.1:7926](http://127.0.0.1:7926/). Import a photo or drag one onto the viewer. Use **EN / 中** to switch language. Stop the service after exports finish with `.\Stop-PhotoCore.ps1`.

### Try the interactive panel

Open **Color → Smart** and drag the handle in the Light pad. Press Escape during a drag to cancel. Releasing a changed handle records one edit. **Pro** exposes individual adjustments.

To request a new panel, enter a short brief and click the panel icon next to the send arrow. The independent designer requires a signed-in, compatible Codex CLI and can use your account quota. It receives the brief, language, tool, point count and field ranges. The built-in panel path omits photo pixels and filenames. Model calls may transmit the brief and field names to the configured provider.

The **arrow** queues an editing request for an agent. **Shape → Ask Codex** selects a portrait preset as intent. A connected agent must claim the request. Automatic notification of a specific conversation requires a separate opt-in and a compatible local Codex daemon. See the [bridge guide](docs/bridge.md).

### Use the SDK

```python
from photocore import Studio
s = Studio()
doc = s.docs()[0]["id"]
d = s.get(doc)
tile = s.pixels(doc, [0, 0, 128, 128], head=d["head"])
print(tile.shape, tile.dtype)
```

- [Codex tools and canvas schema](docs/bridge.md) · [Agent instructions](AGENTS.md) · [Examples](examples/panels)
- [Validation](VALIDATION.md) · [Chinese reference](docs/guide.zh-CN.md) · [Dependencies](THIRD_PARTY.md)

## Local data

The server listens on loopback. Projects, linked filenames, edit history, requests, masks and generated files stay under local project and runtime directories. Back up linked originals separately. Only install reviewed local Python operations. They run with your account privileges. A masked exchange bundle is an explicit handoff to a provider of your choice.

The project is distributed under the [MIT License](LICENSE). External runtimes, models and services have their own terms.
