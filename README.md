<p align="center">
  <img src="assets/logo.svg" alt="polygauge logo" width="96" height="96">
</p>

# polygauge

> Zero-dependency 3D asset inspector and game-ready budget auditor for `.glb`, `.gltf`, and `.obj` files—with mobile/web/desktop presets, HTML performance reports, and optional dark-mode GUI.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies: None](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#installation)

<p align="center">
  <img src="assets/demo.gif" alt="polygauge terminal demo" width="760">
</p>

**Interactive Browser Demo & Product Site:** https://bidarx.github.io/polygauge/

## Platform Presets

| Preset | Max Triangles | Max File Size | Max Texture | UV Required | Normals Required | Power-of-Two Tex |
|---|---:|---:|---:|---|---|---|
| `mobile` | 10,000 | 5 MB | 1024px | Yes | Yes | Yes |
| `web` | 25,000 | 8 MB | 2048px | Yes | Yes | Yes |
| `desktop` | 100,000 | 50 MB | 4096px | Yes | Yes | No |

## Quick Start

```bash
pip install .
polygauge ./assets --preset mobile
polygauge ./assets --preset web --format html -o asset-report.html
polygauge --gui
```

## Interpreting asset budgets

Treat preset thresholds as per-asset screening guidelines, not guaranteed frame-rate targets. Scene performance also depends on instance counts, materials, draw calls, lighting, and the target device. Export Blender assets as glTF or GLB for inspection, then profile the assembled scene in your game engine before shipping.

## Known Limitations
- Does not decode Draco-compressed mesh buffers (`KHR_draco_mesh_compression`) or KTX2/Basis textures (uncompressed PNG/JPEG headers and standard glTF 2.0 accessors are supported natively).
- `.fbx` and `.blend` binary formats are out of scope to keep `polygauge` zero-dependency.

## License

MIT License — see [LICENSE](LICENSE).
