# External software and assets

Latent Forge source is published under [GPL-3.0-only](LICENSE). Installation downloads external projects separately. Check the upstream license and model card for each item before distribution or use in a product.

| Component | Integration and source |
| --- | --- |
| darktable, innoextract | [Pinned downloads and checksums](scripts/dt.ps1) |
| LibRaw via rawpy, OpenCV, Pillow, NumPy, FastAPI, MCP, ONNX Runtime, MediaPipe, PyOpenCL | [Python dependency lock](requirements.lock) |
| HQ-SAM, ViTMatte and MediaPipe task weights | [Model origins and checksums](scripts/models.py) |
| NVIDIA runtime libraries | Optional [CUDA package manifest](scripts/cuda-windows.json) |
| React, TypeScript, Vite, Lucide and Inter | [Web dependencies](web/package-lock.json) |
| Codex CLI | Optional, installed and authenticated separately. The user's provider terms apply. |

The project includes the supplied Latent Forge SVG brand artwork and a dark-interface variant of the aperture mark. The README badges are local SVGs. The repository contains no sample photographs, external model weights, provider credentials or prebuilt third-party runtimes.
