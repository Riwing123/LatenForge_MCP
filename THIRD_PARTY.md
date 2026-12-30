# External software and assets

Latent Forge source is published under [MIT](LICENSE). Installation downloads external projects separately. Check the upstream license and model card for each item before distribution or use in a product.

## Imaging projects

| Role | Projects | Integration |
| --- | --- | --- |
| RAW development and sensor data | [darktable](https://github.com/darktable-org/darktable), [LibRaw](https://github.com/LibRaw/LibRaw), [rawpy](https://github.com/letmaik/rawpy) | [Development](app/darktable.py), [RAW access](app/media.py) |
| Pixel arrays, image I/O and mask drawing | [NumPy](https://github.com/numpy/numpy), [OpenCV](https://github.com/opencv/opencv), [Pillow](https://github.com/python-pillow/Pillow), [tifffile](https://github.com/cgohlke/tifffile), [aggdraw](https://github.com/pytroll/aggdraw) | [Media](app/media.py), [Rendering](app/pixels.py) |
| Selection, matting and landmarks | [HQ-SAM](https://github.com/SysCV/sam-hq), [ViTMatte](https://github.com/hustvl/ViTMatte), [MediaPipe](https://github.com/google-ai-edge/mediapipe) | [Vision](app/vision.py), [Model sources](scripts/models.py) |
| Inference and GPU rendering | [ONNX Runtime](https://github.com/microsoft/onnxruntime), [PyOpenCL](https://github.com/inducer/pyopencl) | [Inference](app/inference.py), [Compute](app/compute.py) |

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
| darktable, innoextract | [Pinned downloads and checksums](scripts/dt.ps1) |
| LibRaw via rawpy, OpenCV, Pillow, NumPy, FastAPI, MCP, ONNX Runtime, MediaPipe, PyOpenCL | [Python dependency lock](requirements.lock) |
| HQ-SAM, ViTMatte and MediaPipe task weights | [Model origins and checksums](scripts/models.py) |
| NVIDIA runtime libraries | Optional [CUDA package manifest](scripts/cuda-windows.json) |
| React, TypeScript, Vite, Lucide and Inter | [Web dependencies](web/package-lock.json) |
| Codex CLI | Optional, installed and authenticated separately. The user's provider terms apply. |

The project includes the supplied Latent Forge SVG brand artwork and a dark-interface variant of the aperture mark. The README badges are local SVGs. The repository contains no sample photographs, external model weights, provider credentials or prebuilt third-party runtimes.
