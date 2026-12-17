"""Unit and CLI tests for polygauge v0.2.0 (binary .glb, .gltf, .obj, presets, HTML report)."""

from __future__ import annotations

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from polygauge.cli import format_html, main
from polygauge.parsers import audit_metrics, inspect_asset, parse_image_dimensions


def make_png_header(width: int, height: int) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    return sig + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0) + b"\x00\x00\x00\x00"


def make_jpeg_header(width: int, height: int) -> bytes:
    # SOI + SOF0 marker with 8-bit precision, height, width
    sof0_body = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    return b"\xff\xd8\xff\xc0" + struct.pack(">H", len(sof0_body) + 2) + sof0_body + b"\xff\xd9"


def make_glb(gltf_obj: dict, bin_payload: bytes) -> bytes:
    json_bytes = json.dumps(gltf_obj).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    bin_padded = bin_payload
    while len(bin_padded) % 4 != 0:
        bin_padded += b"\x00"
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_padded)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    return header + struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes + struct.pack("<II", len(bin_padded), 0x004E4942) + bin_padded


def make_webp_vp8(width: int, height: int) -> bytes:
    frame = b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", width & 0x3FFF, height & 0x3FFF)
    riff_body = b"WEBP" + b"VP8 " + struct.pack("<I", len(frame)) + frame
    return b"RIFF" + struct.pack("<I", len(riff_body)) + riff_body


def make_webp_vp8l(width: int, height: int) -> bytes:
    bits = ((width - 1) & 0x3FFF) | (((height - 1) & 0x3FFF) << 14)
    chunk_data = b"\x2f" + struct.pack("<I", bits)
    pad = b"\x00" * (len(chunk_data) & 1)
    riff_body = b"WEBP" + b"VP8L" + struct.pack("<I", len(chunk_data)) + chunk_data + pad
    return b"RIFF" + struct.pack("<I", len(riff_body)) + riff_body


def make_webp_vp8x(width: int, height: int) -> bytes:
    w_bytes = (width - 1).to_bytes(3, "little")
    h_bytes = (height - 1).to_bytes(3, "little")
    chunk_data = b"\x00\x00\x00\x00" + w_bytes + h_bytes
    riff_body = b"WEBP" + b"VP8X" + struct.pack("<I", len(chunk_data)) + chunk_data
    return b"RIFF" + struct.pack("<I", len(riff_body)) + riff_body


class TestPolyGauge(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parse_png_and_jpeg_dimensions(self) -> None:
        self.assertEqual(parse_image_dimensions(make_png_header(2048, 1024)), (2048, 1024))
        self.assertEqual(parse_image_dimensions(make_jpeg_header(1024, 512)), (1024, 512))

    def test_inspect_glb_with_embedded_texture_and_budgets(self) -> None:
        png = make_png_header(3000, 1500)
        gltf = {
            "asset": {"version": "2.0"},
            "nodes": [{"mesh": 0}],
            "materials": [{"name": "Mat0"}],
            "meshes": [
                {
                    "primitives": [
                        {
                            "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                            "indices": 3,
                            "mode": 4,
                        }
                    ]
                }
            ],
            "accessors": [
                {"count": 24, "min": [-1.0, 0.0, -1.0], "max": [1.0, 2.0, 1.0]},
                {"count": 24},
                {"count": 24},
                {"count": 36},
            ],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(png)}],
            "images": [{"name": "albedo", "mimeType": "image/png", "bufferView": 0}],
        }
        glb_path = self.root / "crate.glb"
        glb_path.write_bytes(make_glb(gltf, png))

        m = inspect_asset(glb_path)
        self.assertEqual(m.triangles, 12)
        self.assertEqual(m.vertices, 24)
        self.assertEqual(m.dimensions, [2.0, 2.0, 2.0])
        self.assertEqual(m.max_texture_dim, 3000)

        violations = audit_metrics(m, max_tris=10, max_tex_dim=2048, require_pot_tex=True)
        self.assertEqual(len(violations), 3)

    def test_inspect_obj_and_presets_and_html_report(self) -> None:
        obj_path = self.root / "cube_quad.obj"
        obj_path.write_text(
            "o Plane\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nvt 0 0\nvn 0 0 1\nusemtl M\nf 1/1/1 2/1/1 3/1/1 4/1/1\n",
            encoding="utf-8",
        )
        m = inspect_asset(obj_path)
        self.assertEqual(m.triangles, 2)
        self.assertTrue(m.has_uvs and m.has_normals)

        out_html = self.root / "report.html"
        with redirect_stdout(io.StringIO()):
            code_pass = main([str(self.root), "--preset", "mobile", "--format", "html", "-o", str(out_html)])
        self.assertEqual(code_pass, 0)
        html_text = out_html.read_text(encoding="utf-8")
        self.assertIn("polygauge 3D Asset Performance Report", html_text)
        self.assertIn("cube_quad.obj", html_text)
        self.assertIn("<!DOCTYPE html>", format_html([m]))

    def test_mobile_preset_fails_missing_uv(self) -> None:
        no_uv = self.root / "bare.obj"
        no_uv.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([str(no_uv), "--preset", "mobile"])
        self.assertEqual(code, 1)
        self.assertIn("Missing UV coordinates", buf.getvalue())

    def test_security_jpeg_zero_len_dos_truncated_glb_and_gltf_path_traversal(self) -> None:
        # 1. Malformed JPEG with seg_len=0 must terminate immediately (no infinite loop!)
        malformed_jpg = b"\xff\xd8\xff\xe0\x00\x00\x00\x00"
        self.assertEqual(parse_image_dimensions(malformed_jpg), (None, None))

        # 2. Truncated GLB chunk must raise ValueError cleanly
        bad_glb = self.root / "trunc.glb"
        bad_glb.write_bytes(struct.pack("<4sIIII", b"glTF", 2, 1000, 500, 0x4E4F534A) + b"{}")
        with self.assertRaises(ValueError):
            inspect_asset(bad_glb)

        # 3. glTF external image URI attempting directory traversal must be ignored
        sub = self.root / "assets"
        sub.mkdir()
        outside_png = self.root / "secret.png"
        outside_png.write_bytes(make_png_header(512, 512))
        gltf_file = sub / "model.gltf"
        gltf_file.write_text(
            json.dumps(
                {
                    "asset": {"version": "2.0"},
                    "images": [{"name": "escape", "uri": "../secret.png"}],
                }
            ),
            encoding="utf-8",
        )
        m = inspect_asset(gltf_file)
        self.assertEqual(m.textures[0].width, None)
        self.assertEqual(m.max_texture_dim, 0)



    def test_parse_webp_vp8_vp8l_vp8x_and_invalid_dimensions(self) -> None:
        self.assertEqual(parse_image_dimensions(make_webp_vp8(800, 600)), (800, 600))
        self.assertEqual(parse_image_dimensions(make_webp_vp8l(1280, 720)), (1280, 720))
        self.assertEqual(parse_image_dimensions(make_webp_vp8x(2048, 1024)), (2048, 1024))
        self.assertEqual(parse_image_dimensions(b"RIFF\x10\x00\x00\x00WEBP"), (None, None))
        self.assertEqual(parse_image_dimensions(b"not-an-image"), (None, None))



    def test_parse_webp_validation_and_odd_chunk_padding(self) -> None:
        vp8 = make_webp_vp8(800, 600)
        self.assertEqual(parse_image_dimensions(vp8[:-1]), (None, None))
        bad_riff = b"RIFF" + struct.pack("<I", 12) + vp8[8:]
        self.assertEqual(parse_image_dimensions(bad_riff), (None, None))

        for ctype, bad_len, payload in (
            (b"VP8 ", 9, b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", 64, 64)),
            (b"VP8L", 4, b"\x2f" + struct.pack("<I", 0)),
            (b"VP8X", 9, b"\x00\x00\x00\x00" + (63).to_bytes(3, "little") + (63).to_bytes(3, "little")),
        ):
            pad = b"\x00" * (len(payload) & 1)
            body = b"WEBP" + ctype + struct.pack("<I", bad_len) + payload + pad
            self.assertEqual(parse_image_dimensions(b"RIFF" + struct.pack("<I", len(body)) + body), (None, None))

        bad_vp8_frame = b"\x00\x00\x00\x00\x00\x00" + struct.pack("<HH", 100, 100)
        bad_vp8_body = b"WEBP" + b"VP8 " + struct.pack("<I", len(bad_vp8_frame)) + bad_vp8_frame
        self.assertEqual(parse_image_dimensions(b"RIFF" + struct.pack("<I", len(bad_vp8_body)) + bad_vp8_body), (None, None))

        bad_vp8l_chunk = b"\x00" + struct.pack("<I", 0)
        bad_vp8l_body = b"WEBP" + b"VP8L" + struct.pack("<I", len(bad_vp8l_chunk)) + bad_vp8l_chunk
        self.assertEqual(parse_image_dimensions(b"RIFF" + struct.pack("<I", len(bad_vp8l_body)) + bad_vp8l_body + b"\x00"), (None, None))

        odd_frame = b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", 320, 240) + b"\xaa"
        odd_body = b"WEBP" + b"VP8 " + struct.pack("<I", len(odd_frame)) + odd_frame + b"\x00"
        odd_blob = b"RIFF" + struct.pack("<I", len(odd_body)) + odd_body
        self.assertEqual(parse_image_dimensions(odd_blob), (320, 240))
        self.assertEqual(parse_image_dimensions(odd_blob[:-1]), (None, None))


if __name__ == "__main__":
    unittest.main()
