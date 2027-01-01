# Validation

## RawTherapee development and color management

See [the architecture and measurements](docs/rawtherapee.md). Run each command in the repository root. The QA tools create disposable projects. The RAW check reads only the supplied test input. Use enough free space for several full-size floating-point results.

```powershell
.\.venv\Scripts\python.exe -m scripts.bench_color
.\.venv\Scripts\python.exe -m scripts.rt_smoke C:\fixtures\test.arw
.\.venv\Scripts\python.exe -m scripts.mcp_smoke
py.exe -3.12 -m scripts.color_e2e
py.exe -3.12 -m scripts.rt_e2e
```

The last two checks use system Python with Playwright and headless Edge. Pass a RAW fixture to `scripts.rt_e2e` to exercise the three reference views. The benchmark reports cold and warm draft latency separately from a quality render and cache hit. The RAW smoke test replays an exported PP3 in the official CLI, compares every linear RGB sample within 0.0001, checks an exact crop against a tagged 16-bit export, verifies history and rehashes the source. The MCP check uses a generated gradient and a random port.

Optional Adobe comparison tools require a local installation and matching reference files. `scripts.compare_raw --prepare SOURCE FOLDER` creates separate ARW copies and Camera Raw sidecars for external comparison. Run the generated JSX in Photoshop with full-size 16-bit uncompressed sRGB output. `--compare FOLDER` checks the references and compares RT neutral adjustments on a common pixel grid. It rejects mismatched geometry. The reference controls have different semantics, so this check is descriptive.

## Reproduce

Run the build from [Quick start](README.md#quick-start) on Windows x64. Unit tests use temporary projects. A real-photo ROI check is skipped if its optional local fixture is absent. OpenCL-specific comparisons may skip when no supported device is available.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix web run build
```

For integration tests, start the main service with at least two photos you can use for testing. The QA server makes a separate database on port 7927 and links existing read-only image objects. The full portrait scenario expects the second photo in the main studio to be a full-body portrait with a visible face. The design fixture uses 5304 × 7952 portrait coordinates. Adapt [the fixture](scripts/portrait_fixture.py) for different framing. The other tests need not use those exact controls.

```powershell
.\Start-PhotoCore.cmd --no-browser
.\.venv\Scripts\python.exe -m scripts.qaserver
```

From another PowerShell session, with Chrome and Playwright installed in the system Python 3.12 environment, run the following.

```powershell
.\scripts\verify.ps1
```

This runs the engine, stdio MCP smoke test, browser edits, editable design, bridge, portrait selections, concurrent chat, live preview and offline masked exchange tests. The QA server uses a test consumer for edit requests.

- `py.exe -3.12 -u -m scripts.portrait_e2e` checks illustrated presets, skin samples, left and right adjustments, streamed Portrait blocks and combined requests without changing the photo revision.
- `py.exe -3.12 -u -m scripts.concurrent_e2e` checks two simulated conversations in one browser, tab rebinding, switching photos during edits, narrow screens, unread dots, acknowledgements and failed requests.

For an additional live Codex design turn, run `py.exe -3.12 -m scripts.bridge_e2e --live`. It requires a signed-in compatible CLI and uses model quota. The live test submits a short design brief and field metadata.

## Custom operation performance

Run `.\.venv\Scripts\python.exe -m scripts.bench_custom` in a fresh process. It uses a disposable project, synthetic RGB16 images and its own trust directory. Each case times one cold call and nine more calls with changing parameters. Every result must match a direct call pixel for pixel.

This Windows run compares the file-based worker at `4cb48e2` with the resident worker. Both columns of repeated calls use the median. Timings cover the operation and image transfer. They exclude UI, base rendering, encoding and export I/O.

| Operation | Preview | Previous repeated calls | Resident first call | Resident repeated calls |
| --- | --- | ---: | ---: | ---: |
| Identity | 1152 × 768 | 211 ms | 234 ms | 6 ms |
| Identity | 1800 × 1200 | 224 ms | 215 ms | 13 ms |
| [Curve](examples/curve.py) | 1152 × 768 | 220 ms | 228 ms | 13 ms |
| [Curve](examples/curve.py) | 1800 × 1200 | 243 ms | 241 ms | 28 ms |

## Mask performance

After changing the native sources, build with `.\scripts\build.ps1`. Run each of these benchmarks in a fresh process from the project root.

```powershell
foreach ($case in @('full','roi','edit')) {
    .\.venv\Scripts\python.exe -m scripts.bench_masks $case
}
```

The synthetic test uses a 6000 × 4000 mask, a 1020 × 680 segmentation map, nine strokes and a 13-pixel feather radius. Figures below are one Windows x64 run. The new process used C++ with no existing GPU context. Times cover mask calculation and result assembly, excluding image encoding and transport. The memory column measures the additional process peak working set across six calls.

| Task | Before | After | Peak increase before → after |
| --- | ---: | ---: | ---: |
| First full mask | 733 ms | 126 ms | 253 → 98 MiB |
| First 512 × 384 region | 732 ms | 14 ms | 254 → 11 MiB |
| Change one brush point and return the full mask, median of five edits after initial render | 715 ms | 47 ms | 254 → 119 MiB |

Each edited frame reused 22 of 24 tiles. The cache holds up to 96 MiB of 16-bit interiors. A stroke can still require rasterization of its full bounding box to preserve antialiased edges. The full benchmark differed from the previous pipeline by at most one 16-bit level after resampling and feathering. The region matched exactly. The OpenCL and C++ feathering tests compare pixel values directly, including inversion and odd image dimensions. Set `PHOTOCORE_REQUIRE_GPU=1` when running pytest to require the GPU comparison on a compatible machine.

## Local P0 checks

- 78 tests passed, including portrait requests, streamed widget validation, lease expiry, cancellation, failed operation rollback, stale UI rejection, malformed scenes, mask protection, tile invalidation, live updates and pixel comparisons.
- All 23 MCP tools were discovered. The smoke test retrieved a compact document summary and both native and reduced crops without committing a photo revision.
- Chrome exercised HQ-SAM, brush refinement, ViTMatte, layers, portrait presets, undo, redo, custom controls, GPU status, LUTs and export.
- A browser preset request was claimed once through the SDK. An edit and receipt appeared in the UI. A new panel arriving during a drag did not interrupt the gesture.
- The live panel designer returned a working scene while a separate contrast edit committed. The new panel preserved the photo head and visual hash.
- The offline patch check changed 3,884 test pixels and zero pixels outside the allowed region. No external image provider was used.

These are local development checks. They do not test provider image quality, automatic wake-up of a dormant desktop conversation, a clean machine installation or PSD round-tripping.
