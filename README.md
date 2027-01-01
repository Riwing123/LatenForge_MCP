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

General-purpose models like GPT have gotten good at editing photos, especially with the return of native multimodal support in newer GPT models. Image generators like image-2.6 can add details the camera never captured.

Ask an image model to redraw the whole photo, though, and you risk **losing detail or distorting the original**. You might also offend a few old-school photographers. (Kidding. Mostly.) Ask a model to code every edit from scratch and you can **burn through your quota** only to end up with an edit that’s hard to control and even harder to fine-tune.

That’s why we built Latent Forge. Coding agents can save tokens by reusing open-source tools. For complex edits that code alone can’t yet handle, the agent can use ImageGen to change a specific part of the photo. Live previews in the web panel show you the changes as the agent works. You can fine-tune the result locally without sending another request.

- For **automatic masking**, HQ-SAM selects the subject and ViTMatte picks up fine details like strands of hair.
- We use **RawTherapee to decode RAW files** and give the agent an accurate color reference. Building a RAW pipeline that produces pleasing colors while staying true to the scene takes years of experience. That’s a bit much for me to tackle solo.
- **Local repair** uses nearby pixels to heal blemishes, dust and fine scratches on an adjustable, reversible layer. Under the [studio protocol](AGENTS.md#工具调用边界), the agent prefers local cleanup and weighs quality, distortion risk and cost when choosing ImageGen for a new reference or a masked local composite.

We chose these [open-source projects](#open-source-projects) for the way they handle everyday tasks like developing RAW files and masking fine hair. You can configure them yourself and add other tools.

You’ll find the kind of portrait presets you’d expect in a commercial photo editor. A preset gives the coding agent a starting point. The agent then works out how to edit that particular portrait, so one or two sliders don’t limit what you can ask for.

We took a cue from OpenAI’s Intelligent UI. A dedicated agent designs a **custom panel** for each edit and streams its controls into the workspace. You can then fine-tune the result yourself without asking the agent again.

Latent Forge provides tools you can combine. **The agent decides which tools to use and how to apply them based on the photo and your request.** The Latent Forge skill picks up requests from the panel and delivers the results without imposing a fixed workflow or visual style. **Models like GPT-6.3 can already plan and carry out a photo edit, so I leave those decisions to the agent. You can still describe your preferred workflow and aesthetic in a system prompt and refer to local images by number.**

Latent Forge runs on the PhotoCore engine. You can work on the same project in the local web editor, Codex, Python, or the command line. **Your original stays separate**, and each photo can have its own controls and panels.

## Quick start

On Windows x64, install Python 3.12 with the `py` launcher, Node.js 22.12+ or 24 with npm, PowerShell 7, and a C++20 compiler such as MSYS2 UCRT64 GCC. Run these commands in PowerShell from the repository root.

```powershell
.\scripts\bootstrap.ps1
.\Start-PhotoCore.cmd
```

On the first run, the setup script downloads dependencies, RawTherapee 5.13, and model weights, then builds the native library and web editor. For CUDA inference, add `-Cuda` to the first command.

The new project is `data/Studio-RT.pcore`. Older projects are left untouched. Setup also attempts a native staged preview build. Use `-CliOnly` to skip that build. See [runtime and tests](docs/rawtherapee.md).

The launcher starts the service silently. Open the [local editor](http://127.0.0.1:7926/) yourself, or run `.\Start-PhotoCore.cmd --browser` to open your system browser. Use **EN / 中** in the top bar to switch languages. Once your exports finish, run `.\Stop-PhotoCore.ps1` to stop the service.

When editing a photo in the Codex desktop app, the agent opens the WebUI in the current chat’s **right panel** by default. You can watch operations and temporary previews there. Turn off **Follow Codex** beside the prompt to stay on the current photo. [Live editing and quiet mode](docs/bridge.md#live-editing)

## Try the interactive panel

1. Select **Smart** on the toolbar and drag the dot to adjust warmth and exposure together. Press Esc while dragging to cancel, or release the mouse button to record one edit.
2. In **Shape**, choose examples for **Face**, **Mouth**, **Skin** or **Body**. A notice confirms the photo is unchanged. Combine adjustments, set the intensity and optionally add instructions. When you see **Linked to this chat**, click the send arrow. Codex picks up the request and tailors the edit to the photo.
3. Return to **Smart** to [fine-tune that edit](docs/bridge.md#one-edit-one-receipt). Drag to preview changes and release to save. No additional Codex request is needed.
4. If the edit has left and right contour controls, type “Show the left and right contours on one graph and let me drag both curves.” Click the **panel icon** next to the send arrow. A separate agent arranges the existing controls. Layout updates stay out of the photo’s undo history.

To generate a panel, sign in to a compatible version of the Codex CLI. Design requests may use your account quota. The built-in designer receives only your brief, language, tool name, control point count, field names, labels and ranges. Keep private information out of these inputs, which may go to your model provider.

The right panel links to its own conversation automatically. To work from other photo folders on Windows, run `.\scripts\install_skill.ps1` once from this checkout to link the [Latent Forge skill](.agents/skills/latent-forge/SKILL.md). The chat receives a single line with the skill name and request ID. Sending an edit requires a signed-in Codex CLI and may use your account quota. The receipt shows progress and offers a retry on failure. The editor never falls back to a native portrait preset. Standalone browser tabs default to queue-only mode. [Conversation routing and recovery](docs/bridge.md#conversation-routing)

Edit photos in multiple conversations at once. The top of each panel lists queued and running edits for that chat. A blue dot appears in the top-right corner of a filmstrip thumbnail when an edit is ready. Click the photo to dismiss its dot. Conversations share photo history, so stale edits cannot overwrite a newer version.

## Tools

- **[RawTherapee development](docs/rawtherapee.md)** shares a PP3 recipe between the inspector and Codex. Compare standard, neutral and Unclipped references and inspect sensor data via LibRaw.
- **[Manage color](docs/color-management.md)** with linear Rec.2020 masters, clipping, gamut warnings, Lab samples, RGB and CMYK soft proofing.
- **Prompts** opens the shared [Markdown workflow](WORKFLOW.md), the read-only [studio protocol](AGENTS.md) and the local tool inventory. **Aesthetic preferences** starts empty. Write your preferences or ask Codex to record them, and cite reference images by number using local paths or web addresses. Changes apply to new edits.
- **Reuse local LUTs** in **Color → Pro → LUT library**. Import a single `.cube` to apply it immediately, or import multiple files or a folder to save them for later. Search, rename and apply LUTs across photos in the same project. Removing a library entry keeps its files and saved edits.
- **Create masks and composites** with HQ-SAM, ViTMatte, point selections, and brush strokes. Lock pixels, import a patch, and compare lossless previews.
- **Reshape a portrait** with multiple control points, displacement fields, protected regions, and custom adjustment channels. The agent can design a different warp for each photo.
- **Check compute status** for CPU and OpenCL processing and see whether supported models are using CUDA for inference.

### Use the SDK

With the editor running and at least one photo imported, run this example from the repository root to read a 128 × 128 pixel region at full resolution.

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

**Export** previews a saved revision and writes a new JPEG, PNG, TIFF, WebP or PSD in the project's `exports` directory. Choose dimensions, resampling, print resolution, ICC conversion and format-specific settings. Use a tagged 16-bit RGB TIFF for further editing, a separated TIFF with a printer profile for CMYK, or a 32-bit linear Rec.2020 TIFF for float workflows. Layered PSD preserves pixel layers and their masks, visibility, opacity and blend modes. Development, tone, warps and custom operations render into the base layer. An optional hidden original contains the imported RGB image. It is off by default.

Open **Library** to manage indexed folders, the filmstrip and storage. Removing folder entries only changes the index. Clearing the filmstrip hides the photos. Restore them under **Filmstrip → Hidden**. **Storage** shows project usage and lets you clear regenerable cache files. Original photos, edits and exports remain intact.

The server listens on loopback. The source distribution excludes your projects, original photos, model weights, event queue, and credentials. Back up linked originals separately. Custom Python operations run with your account privileges, so only run code you’ve reviewed.

PhotoCore prepares image crops and masks locally. You decide whether to send them to an external provider.

The project is distributed under the [MIT License](LICENSE). External runtimes, models and services have their own terms.

## Open-source projects

| Project | How Latent Forge uses it | Repository |
| --- | --- | --- |
| Little CMS 2 | Converts ICC colors, handles print proofs and measures color differences. | [mm2/Little-CMS](https://github.com/mm2/Little-CMS) |
| RawTherapee 5.13 | RAW development, global adjustments, detail processing and Lensfun corrections. | [RawTherapee](https://github.com/RawTherapee/RawTherapee/tree/5.13) |
| LibRaw | Decodes camera RAW files and exposes sensor data. | [LibRaw/LibRaw](https://github.com/LibRaw/LibRaw) |
| HQ-SAM | Selects subjects from points or a bounding box. | [SysCV/sam-hq](https://github.com/SysCV/sam-hq) |
| ViTMatte | Refines transparency around hair and other fine edges. | [hustvl/ViTMatte](https://github.com/hustvl/ViTMatte) |
| MediaPipe | Detects face and body landmarks and segments portrait regions. | [google-ai-edge/mediapipe](https://github.com/google-ai-edge/mediapipe) |

See [Third-party software and assets](THIRD_PARTY.md) for model downloads, libraries and development tools.
