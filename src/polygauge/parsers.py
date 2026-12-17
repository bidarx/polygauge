"""Pure-stdlib parsers for .glb, .gltf, and .obj 3D assets (including embedded image dimensions)."""

from __future__ import annotations

import base64
import json
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_EXTENSIONS = {".glb", ".gltf", ".obj"}

# glTF primitive modes
MODE_TRIANGLES = 4
MODE_TRIANGLE_STRIP = 5
MODE_TRIANGLE_FAN = 6


@dataclass(frozen=True)
class TextureInfo:
    name: str
    width: int | None
    height: int | None
    mime_type: str | None = None

    @property
    def is_power_of_two(self) -> bool | None:
        if not self.width or not self.height:
            return None
        return (self.width & (self.width - 1) == 0) and (self.height & (self.height - 1) == 0)


@dataclass
class AssetMetrics:
    path: str
    format: str
    file_size_bytes: int
    vertices: int = 0
    triangles: int = 0
    meshes: int = 0
    primitives: int = 0
    nodes: int = 0
    materials: int = 0
    animations: int = 0
    has_normals: bool = False
    has_uvs: bool = False
    bounds_min: list[float] | None = None
    bounds_max: list[float] | None = None
    textures: list[TextureInfo] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)

    @property
    def file_size_mb(self) -> float:
        return self.file_size_bytes / (1024 * 1024)

    @property
    def max_texture_dim(self) -> int:
        dims = [max(t.width or 0, t.height or 0) for t in self.textures]
        return max(dims) if dims else 0

    @property
    def dimensions(self) -> list[float] | None:
        if not self.bounds_min or not self.bounds_max:
            return None
        return [round(self.bounds_max[i] - self.bounds_min[i], 4) for i in range(3)]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["file_size_mb"] = round(self.file_size_mb, 3)
        d["max_texture_dim"] = self.max_texture_dim
        d["dimensions"] = self.dimensions
        return d


def parse_image_dimensions(data: bytes) -> tuple[int | None, int | None]:
    """Read (width, height) from PNG, JPEG, or WebP binary header without third-party libraries."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return w, h

    # JPEG SOF marker scan
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        n = len(data)
        while idx + 4 < n:
            if data[idx] != 0xFF:
                idx += 1
                continue
            while idx < n and data[idx] == 0xFF:
                idx += 1
            if idx >= n:
                break
            marker = data[idx]
            idx += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if idx + 2 > n:
                break
            seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
            if seg_len < 2:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3) and idx + 7 <= n:
                h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                return w, h
            idx += seg_len

    # WebP RIFF container: VP8 (lossy), VP8L (lossless), VP8X (extended)
    if len(data) >= 20 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        riff_size = struct.unpack("<I", data[4:8])[0]
        riff_end = 8 + riff_size
        if riff_size < 12 or riff_end > len(data):
            return None, None

        chunk_type = data[12:16]
        chunk_size = struct.unpack("<I", data[16:20])[0]
        chunk_end = 20 + chunk_size + (chunk_size & 1)
        if chunk_end > riff_end:
            return None, None

        if chunk_type == b"VP8 " and chunk_size >= 10:
            if data[23:26] == b"\x9d\x01\x2a":
                raw_w, raw_h = struct.unpack("<HH", data[26:30])
                return raw_w & 0x3FFF, raw_h & 0x3FFF
        elif chunk_type == b"VP8L" and chunk_size >= 5:
            if data[20] == 0x2F:
                bits = struct.unpack("<I", data[21:25])[0]
                width = (bits & 0x3FFF) + 1
                height = ((bits >> 14) & 0x3FFF) + 1
                return width, height
        elif chunk_type == b"VP8X" and chunk_size >= 10:
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return width, height

    return None, None


def _count_tris(mode: int, count: int) -> int:
    if mode == MODE_TRIANGLES:
        return count // 3
    if mode in (MODE_TRIANGLE_STRIP, MODE_TRIANGLE_FAN):
        return max(0, count - 2)
    return 0


def _merge_bounds(
    cur_min: list[float] | None,
    cur_max: list[float] | None,
    new_min: list[float] | None,
    new_max: list[float] | None,
) -> tuple[list[float] | None, list[float] | None]:
    if new_min and len(new_min) == 3:
        if cur_min is None:
            cur_min = [float(x) for x in new_min]
        else:
            cur_min = [min(cur_min[i], float(new_min[i])) for i in range(3)]
    if new_max and len(new_max) == 3:
        if cur_max is None:
            cur_max = [float(x) for x in new_max]
        else:
            cur_max = [max(cur_max[i], float(new_max[i])) for i in range(3)]
    return cur_min, cur_max


def inspect_gltf_json(gltf: dict[str, Any], path: Path, bin_chunk: bytes | None = None) -> AssetMetrics:
    """Inspect a parsed glTF 2.0 JSON dictionary (from .gltf or .glb)."""
    metrics = AssetMetrics(
        path=str(path),
        format=path.suffix.lower().lstrip("."),
        file_size_bytes=path.stat().st_size,
        meshes=len(gltf.get("meshes", [])),
        nodes=len(gltf.get("nodes", [])),
        materials=len(gltf.get("materials", [])),
        animations=len(gltf.get("animations", [])),
    )

    accessors = gltf.get("accessors", [])
    buffer_views = gltf.get("bufferViews", [])

    has_normals_all = True
    has_uvs_all = True
    saw_prim = False

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            saw_prim = True
            metrics.primitives += 1
            attrs = prim.get("attributes", {})
            mode = prim.get("mode", MODE_TRIANGLES)

            if "NORMAL" not in attrs:
                has_normals_all = False
            if "TEXCOORD_0" not in attrs:
                has_uvs_all = False

            pos_idx = attrs.get("POSITION")
            pos_count = 0
            if isinstance(pos_idx, int) and 0 <= pos_idx < len(accessors):
                acc = accessors[pos_idx]
                pos_count = int(acc.get("count", 0))
                metrics.vertices += pos_count
                metrics.bounds_min, metrics.bounds_max = _merge_bounds(
                    metrics.bounds_min,
                    metrics.bounds_max,
                    acc.get("min"),
                    acc.get("max"),
                )

            idx_acc_idx = prim.get("indices")
            if isinstance(idx_acc_idx, int) and 0 <= idx_acc_idx < len(accessors):
                idx_count = int(accessors[idx_acc_idx].get("count", 0))
                metrics.triangles += _count_tris(mode, idx_count)
            else:
                metrics.triangles += _count_tris(mode, pos_count)

    metrics.has_normals = saw_prim and has_normals_all
    metrics.has_uvs = saw_prim and has_uvs_all

    # Inspect images / embedded textures
    for idx, img in enumerate(gltf.get("images", [])):
        name = str(img.get("name") or img.get("uri") or f"image_{idx}")
        mime = img.get("mimeType")
        img_bytes: bytes | None = None

        bv_idx = img.get("bufferView")
        if isinstance(bv_idx, int) and 0 <= bv_idx < len(buffer_views) and bin_chunk is not None:
            bv = buffer_views[bv_idx]
            offset = int(bv.get("byteOffset", 0))
            length = int(bv.get("byteLength", 0))
            img_bytes = bin_chunk[offset : offset + length]
        elif isinstance(img.get("uri"), str):
            uri = img["uri"]
            if uri.startswith("data:") and ";base64," in uri:
                try:
                    img_bytes = base64.b64decode(uri.split(";base64,", 1)[1])
                except ValueError:
                    img_bytes = None
            elif "://" not in uri:
                base_dir = path.parent.resolve()
                ext_path = (base_dir / uri).resolve()
                if ext_path.is_relative_to(base_dir) and ext_path.is_file():
                    try:
                        img_bytes = ext_path.read_bytes()
                    except OSError:
                        img_bytes = None

        w, h = parse_image_dimensions(img_bytes) if img_bytes else (None, None)
        metrics.textures.append(TextureInfo(name=name, width=w, height=h, mime_type=mime))

    return metrics


def inspect_glb(path: Path) -> AssetMetrics:
    """Parse a binary .glb (glTF 2.0) file."""
    data = path.read_bytes()
    if len(data) < 20:
        raise ValueError(f"File too small to be a valid GLB: {path}")
    magic, version, _total_len = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        raise ValueError(f"Invalid GLB magic header in {path}")
    if version != 2:
        raise ValueError(f"Unsupported GLB version {version} in {path}")

    offset = 12
    json_chunk: bytes | None = None
    bin_chunk: bytes | None = None

    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        if offset + chunk_len > len(data):
            raise ValueError(f"Truncated GLB chunk in {path} (declared {chunk_len} bytes)")
        chunk_data = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            json_chunk = chunk_data
        elif chunk_type == 0x004E4942:  # BIN
            bin_chunk = chunk_data

    if json_chunk is None:
        raise ValueError(f"Missing JSON chunk in GLB: {path}")

    gltf = json.loads(json_chunk.decode("utf-8"))
    return inspect_gltf_json(gltf, path, bin_chunk=bin_chunk)


def inspect_gltf(path: Path) -> AssetMetrics:
    """Parse a JSON .gltf file."""
    gltf = json.loads(path.read_text(encoding="utf-8"))
    return inspect_gltf_json(gltf, path, bin_chunk=None)


def inspect_obj(path: Path) -> AssetMetrics:
    """Parse a Wavefront .obj file."""
    metrics = AssetMetrics(
        path=str(path),
        format="obj",
        file_size_bytes=path.stat().st_size,
    )
    objects: set[str] = set()
    materials: set[str] = set()
    vt_count = 0
    vn_count = 0

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            tag = parts[0]
            if tag == "v" and len(parts) >= 4:
                metrics.vertices += 1
                try:
                    coords = [float(parts[1]), float(parts[2]), float(parts[3])]
                    metrics.bounds_min, metrics.bounds_max = _merge_bounds(
                        metrics.bounds_min, metrics.bounds_max, coords, coords
                    )
                except ValueError:
                    pass
            elif tag == "vt":
                vt_count += 1
            elif tag == "vn":
                vn_count += 1
            elif tag == "f" and len(parts) >= 4:
                # Fan triangulation for quads/n-gons
                metrics.triangles += len(parts) - 3
            elif tag in ("o", "g") and len(parts) >= 2:
                objects.add(parts[1])
            elif tag == "usemtl" and len(parts) >= 2:
                materials.add(parts[1])

    metrics.meshes = max(1, len(objects)) if metrics.vertices > 0 else 0
    metrics.primitives = metrics.meshes
    metrics.nodes = metrics.meshes
    metrics.materials = len(materials)
    metrics.has_uvs = vt_count > 0
    metrics.has_normals = vn_count > 0
    return metrics


def inspect_asset(path: str | Path) -> AssetMetrics:
    """Inspect a .glb, .gltf, or .obj file."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".glb":
        return inspect_glb(p)
    if ext == ".gltf":
        return inspect_gltf(p)
    if ext == ".obj":
        return inspect_obj(p)
    raise ValueError(f"Unsupported 3D asset extension '{ext}' for {p}")


def audit_metrics(
    metrics: AssetMetrics,
    *,
    max_tris: int | None = None,
    max_mb: float | None = None,
    max_tex_dim: int | None = None,
    require_uv: bool = False,
    require_normals: bool = False,
    require_pot_tex: bool = False,
) -> list[str]:
    """Evaluate budget rules against an AssetMetrics object and populate violations."""
    violations: list[str] = []
    if max_tris is not None and metrics.triangles > max_tris:
        violations.append(f"Triangles {metrics.triangles:,} exceeds budget {max_tris:,}")
    if max_mb is not None and metrics.file_size_mb > max_mb:
        violations.append(f"File size {metrics.file_size_mb:.2f} MB exceeds budget {max_mb:.2f} MB")
    if max_tex_dim is not None and metrics.max_texture_dim > max_tex_dim:
        violations.append(f"Texture dimension {metrics.max_texture_dim}px exceeds budget {max_tex_dim}px")
    if require_uv and not metrics.has_uvs:
        violations.append("Missing UV coordinates (TEXCOORD_0 / vt)")
    if require_normals and not metrics.has_normals:
        violations.append("Missing vertex normals (NORMAL / vn)")
    if require_pot_tex:
        for tex in metrics.textures:
            if tex.is_power_of_two is False:
                violations.append(f"Non-power-of-two texture '{tex.name}' ({tex.width}x{tex.height})")

    metrics.violations = violations
    return violations
