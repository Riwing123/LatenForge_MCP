# External software and assets

Latent Forge source is published under [MIT](LICENSE). Installation downloads external projects separately. Check the upstream license and model card for each item before distribution or use in a product.

## Imaging projects

| Role | Projects | Integration |
| --- | --- | --- |
| RAW development and sensor data | [RawTherapee](https://github.com/RawTherapee/RawTherapee), [LibRaw](https://github.com/LibRaw/LibRaw), [rawpy](https://github.com/letmaik/rawpy) | [Development](app/rawtherapee.py), [RAW access](app/media.py) |
| ICC transforms and proofing | [Little CMS 2](https://github.com/mm2/Little-CMS) ([MIT license](https://github.com/mm2/Little-CMS/blob/master/LICENSE)) | [C API binding and profile construction](app/icc.py), [Proofing](app/color.py) |
| Pixel arrays, image I/O and mask drawing | [NumPy](https://github.com/numpy/numpy), [OpenCV](https://github.com/opencv/opencv), [Pillow](https://github.com/python-pillow/Pillow), [tifffile](https://github.com/cgohlke/tifffile), [aggdraw](https://github.com/pytroll/aggdraw) | [Media](app/media.py), [Rendering](app/pixels.py) |
| Selection, matting and landmarks | [HQ-SAM](https://github.com/SysCV/sam-hq), [ViTMatte](https://github.com/hustvl/ViTMatte), [MediaPipe](https://github.com/google-ai-edge/mediapipe) | [Vision](app/vision.py), [Model sources](scripts/models.py) |
| Inference and GPU rendering | [ONNX Runtime](https://github.com/microsoft/onnxruntime), [PyOpenCL](https://github.com/inducer/pyopencl) | [Inference](app/inference.py), [Compute](app/compute.py) |

On Windows the [pinned RawTherapee package](scripts/rt.ps1) supplies the Little CMS 2 DLL. Built-in RGB profiles are created locally from colorimetric definitions. User-imported ICC files stay in the project. The optional Photoshop and Camera Raw verification scripts require the user's own installations and reference profiles. No Adobe profile or application is distributed here.

The [model installer](scripts/models.py) downloads HQ-SAM weights from [X-AnyLabeling](https://github.com/CVHub520/X-AnyLabeling/releases/tag/v2.0.0) and ViTMatte weights from [rembg](https://github.com/danielgatis/rembg/releases/tag/v0.0.0). It also lists the MediaPipe model URLs and checksums for all downloads.

## Editor, server and development tools

- **Web editor** — [React](https://github.com/react/react), [TypeScript](https://github.com/microsoft/TypeScript), [DefinitelyTyped](https://github.com/DefinitelyTyped/DefinitelyTyped), [Vite](https://github.com/vitejs/vite), [Lucide](https://github.com/lucide-icons/lucide) and [Inter](https://github.com/rsms/inter) via [Fontsource](https://github.com/fontsource/fontsource).
- **Local server** — [FastAPI](https://github.com/fastapi/fastapi), [Starlette](https://github.com/Kludex/starlette), [Uvicorn](https://github.com/Kludex/uvicorn), [websockets](https://github.com/python-websockets/websockets) and [python-multipart](https://github.com/Kludex/python-multipart).
- **SDK and agent integration** — [HTTPX](https://github.com/encode/httpx), [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and [Codex CLI](https://github.com/openai/codex).
- **Setup and builds** — [innoextract](https://github.com/dscharrer/innoextract) ([Windows build](https://github.com/UserUnknownFactor/innoextract_win)), [PySocks](https://github.com/Anorov/PySocks), [CMake](https://github.com/Kitware/CMake) and [Ninja](https://github.com/ninja-build/ninja).
- **Testing** — [pytest](https://github.com/pytest-dev/pytest) and [Playwright for Python](https://github.com/microsoft/playwright-python).

## Installation sources

| Component | Integration and source |
| --- | --- |
| RawTherapee, innoextract | [Pinned downloads and checksums](scripts/rt.ps1) |
| LibRaw via rawpy, OpenCV, Pillow, NumPy, FastAPI, MCP, ONNX Runtime, MediaPipe, PyOpenCL | [Python dependency lock](requirements.lock) |
| HQ-SAM, ViTMatte and MediaPipe task weights | [Model origins and checksums](scripts/models.py) |
| NVIDIA runtime libraries | Optional [CUDA package manifest](scripts/cuda-windows.json) |
| React, TypeScript, Vite, Lucide and Inter | [Web dependencies](web/package-lock.json) |
| Codex CLI | Optional, installed and authenticated separately. The user's provider terms apply. |

The project includes the supplied Latent Forge SVG brand artwork and a dark-interface variant of the aperture mark. The README badges are local SVGs. The repository contains no sample photographs, external model weights, provider credentials or prebuilt third-party runtimes.

## RawTherapee integration

The [headless entry point](native/rt_worker.cc) links against RawTherapee 5.13 for both staged preview and full development. It is GPL-3.0-or-later. The [build script](scripts/build_rt_worker.ps1) works on a separate copy of the [upstream source](https://github.com/RawTherapee/RawTherapee/tree/5.13) and adds in-memory PP3 handling. The local [MSYS2 package list](scripts/rt-worker-packages.sha256) includes [Lensfun](https://github.com/lensfun/lensfun). The [official release](https://www.rawtherapee.com/downloads/5.13/) provides the profiles and libraries. Its CLI is used only for independent validation. The installer, build tree, DLLs and worker stay in the ignored runtime directory.
