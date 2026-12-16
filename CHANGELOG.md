# Changelog

## [0.2.1] - 2026-12-16
### Fixed
- Fixed infinite loop DoS in JPEG SOF parser when seg_len < 2.
- Blocked directory path traversal in external .gltf image URIs.
- Added bounds checking for truncated GLB chunks and converted .obj parsing to O(1)-memory streaming.
- Configured uff, mypy --strict, and optional [dev] dependencies (zero runtime dependencies preserved).

## [0.2.0] - 2026-12-14
### Added
- Built-in game asset presets: `--preset mobile`, `--preset web`, and `--preset desktop`.
- Dark-mode HTML performance report (`--format html`, `-o report.html`).
- Optional lightweight dark-mode Tkinter GUI (`polygauge --gui`) with folder/file picker, preset audit, Copy Markdown, and Export HTML.
- Project logo (`assets/logo.svg`) and package-build CI validation.

## [0.1.0] - 2026-12-14
### Added
- Initial release with zero-dependency `.glb`, `.gltf`, and `.obj` parsing, embedded PNG/JPEG dimension checks, bounding boxes, and budget flags.
