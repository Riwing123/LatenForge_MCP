# Validation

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

This runs the engine, stdio MCP smoke test, browser edits, editable design, bridge and offline masked exchange. For an additional live Codex design turn, run `py.exe -3.12 -m scripts.bridge_e2e --live`. It requires a signed-in compatible CLI and uses model quota. The live test submits a short design brief and field metadata.

## Local P0 checks

- 25 engine and protocol tests passed, including lease expiry, cancellation, failed operation rollback, stale UI rejection, malformed scenes, mask protection and pixel comparisons.
- All 21 MCP tools were discovered. The smoke test retrieved a document crop and preview without committing a photo revision.
- Chrome exercised HQ-SAM, brush refinement, ViTMatte, layers, portrait presets, undo, redo, custom controls, GPU status, LUTs and export.
- A browser preset request was claimed once through the SDK. An edit and receipt appeared in the UI. A new panel arriving during a drag did not interrupt the gesture.
- The live panel designer returned a working scene while a separate contrast edit committed. The new panel preserved the photo head and visual hash.
- The offline patch check changed 3,884 test pixels and zero pixels outside the allowed region. No external image provider was used.

These are local development checks. They do not test provider image quality, automatic wake-up of a dormant desktop conversation, a clean machine installation or PSD round-tripping.
