# External software and assets

Latent Forge source is published under [MIT](LICENSE). Installation downloads external projects separately. Check the upstream license and model card for each item before distribution or use in a product.

## Imaging projects

The README counts **13 open-source projects** used for imaging and inference. LibRaw and its Python binding rawpy are separate projects. Each model family counts once, regardless of the number of weight files. The count excludes web and server frameworks, build tools, indirect dependencies and external generation services.

| Role | Projects | Count | Integration |
| --- | --- | ---: | --- |
| RAW development and sensor data | darktable, LibRaw, rawpy | 3 | [Development](app/darktable.py), [RAW access](app/media.py) |
| Pixel arrays, image I/O and mask drawing | NumPy, OpenCV, Pillow, tifffile, aggdraw | 5 | [Media](app/media.py), [Rendering](app/pixels.py) |
| Selection, matting and landmarks | HQ-SAM, ViTMatte, MediaPipe | 3 | [Vision](app/vision.py), [Model sources](scripts/models.py) |
| Inference and GPU rendering | ONNX Runtime, PyOpenCL | 2 | [Inference](app/inference.py), [Compute](app/compute.py) |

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
