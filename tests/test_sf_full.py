"""Tests for harvest/sf_full.py visual gate + helpers.

The visual-gate thresholds are calibrated on the 2026-12-02 benchmark set
(robot/dragon/spaceships/knight, 18 models) and validated against two
known-good GLBs (ink 0.67/0.54, std 118/121.6) plus one degenerate GLB
(ink 0.0, std 0.7 -> fail).
"""
import os
import struct
import json
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "harvest"))

import pytest


def _make_glb(path, verts, faces):
    V = struct.pack("<%df" % (len(verts) * 3), *[c for v in verts for c in v])
    F = struct.pack("<%dI" % (len(faces) * 3), *[i for t in faces for i in t])
    gltf = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0},
                                        "indices": 1}]}],
            "accessors": [{"bufferView": 0, "componentType": 5126,
                          "count": len(verts), "type": "VEC3"},
                         {"bufferView": 1, "componentType": 5125,
                          "count": len(faces) * 3, "type": "SCALAR"}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0,
                             "byteLength": len(V)},
                            {"buffer": 0, "byteOffset": len(V),
                             "byteLength": len(F)}],
            "buffers": [{"byteLength": len(V) + len(F)}]}
    js = json.dumps(gltf).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    blob = V + F
    blob += b"\0" * ((4 - len(blob) % 4) % 4)
    with open(path, "wb") as f:
        f.write(b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<I", len(js)) + b"JSON" + js)
        f.write(struct.pack("<I", len(blob)) + b"BIN\x00" + blob)


BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"


class TestVisualGate:
    def test_gate_passes_textured_robot(self, tmp_path):
        """Known-good textured robot GLB must pass.

        Uses the uniforms-decoded robot (uQVS/uQVT fix, 2026-12-02 round 3):
        the previous benchmark GLB rendered as a pitch-black silhouette
        (mean_lit 6.4) because multi-material slots 1..N were unshaded —
        exactly what mean_lit now detects.
        """
        cand = "/tmp/sf_fix_robot/81914abdc5b64b259d36ec7044118949/textured.glb"
        if not os.path.exists(cand):
            pytest.skip("benchmark robot GLB not present")
        from sf_full import visual_gate
        r = visual_gate(cand)
        assert r["rendered"], r
        assert r["pass"], r
        assert 0.005 < r["ink"] < 0.90
        assert r["color_std"] > 8
        assert 60 < r["mean_lit"] < 245, r  # black-silhouette detection

    def test_gate_fails_degenerate(self, tmp_path):
        """All-origin mesh renders blank and must fail."""
        p = tmp_path / "degenerate.glb"
        _make_glb(str(p), [(0, 0, 0)] * 100, [(0, 1, 2)] * 33)
        if not os.path.exists(BLENDER):
            pytest.skip("Blender not installed")
        from sf_full import visual_gate
        r = visual_gate(str(p))
        assert r["rendered"]
        assert not r["pass"]
        assert r["ink"] < 0.02

    def test_gate_threshold_band(self):
        """The calibrated band itself: healthy renders measured 0.5-35% ink
        (small models at 240px gate res sit low), std >= 9.7 (uniform grey
        robot at 240px), and mean_lit 90-210; gate bounds must contain those."""
        # import without running the (network) module functions
        from sf_full import visual_gate as vg
        import inspect
        src = inspect.getsource(vg)
        assert "0.005 < ink < 0.90" in src
        assert "std > 8" in src
        assert "60 < mean_lit < 245" in src  # black-silhouette detection
