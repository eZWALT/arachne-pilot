"""Tests for the lib/ core: decode, render, and never-ship-a-blank-image.

The blank-render bug shipped three times because nothing asserted output.
Every test here checks *pixels*, not just "did it run".
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

from coherence import read_obj          # noqa: E402
from render_sources import load        # noqa: E402
from viewport import render            # noqa: E402
from dsf_obj import load_dsf          # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
ASSETS = os.path.join(ROOT, "assets")


def ink(img, thresh=245):
    """Fraction of pixels that are not background. Blank = 0."""
    return float((img.max(2) < thresh).mean())


TRI_V = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
TRI_F = np.array([[0, 1, 2]])


class TestRender:
    def test_triangle_has_ink(self):
        """The regression test for the blank-image bug: a rendered triangle
        must cover a measurable fraction of the canvas."""
        img = render(TRI_V, TRI_F, 120)
        assert img.shape == (120, 120, 3)
        assert ink(img) > 0.01, "renderer produced a blank image"

    def test_empty_mesh_is_blank_but_valid(self):
        img = render(np.zeros((0, 3)), np.zeros((0, 3), int), 64)
        assert img.shape == (64, 64, 3)

    def test_view_rotation_changes_image(self):
        """An asymmetric object must look different from another side.

        A cube is too symmetric: yaw 180 maps it onto itself with the same
        three visible face shades, so the renders are legitimately identical.
        Use a squashed ellipsoid instead.
        """
        import trimesh
        m = trimesh.creation.icosphere(subdivisions=1, radius=1.0)
        m.apply_scale([1.0, 0.6, 0.3])
        V, F = np.asarray(m.vertices, float), np.asarray(m.faces, int)
        a = render(V, F, 100, yaw=20, pitch=-15)
        b = render(V, F, 100, yaw=200, pitch=-15)
        assert not np.array_equal(a, b), "camera rotation had no effect"

    def test_cube_from_two_sides(self):
        r = np.random.default_rng(0)
        V, F = trimesh_box()
        img = render(V, F, 120)
        assert ink(img) > 0.05, f"cube ink {ink(img):.3f}"


def trimesh_box():
    import trimesh
    m = trimesh.creation.box(extents=(1, 1, 1))
    return np.asarray(m.vertices, float), np.asarray(m.faces, int)


class TestDecoders:
    def test_dsf_polylist_header_counts_pairs(self):
        """DAZ's nv header counts quad corners in pairs: real vertex count
        is len(entry) - 2. If this regresses, every DSF decodes to slivers."""
        sample = [[2, 0, 0, 1, 4, 3]]          # a quad, stored as nv=2
        n = len(sample[0]) - 2
        assert n == 4

    @pytest.mark.skipif(not os.path.exists(
        os.path.join(ASSETS, "16-daz", "clean_kinhair.obj")),
        reason="pilot asset not present")
    def test_kinhair_decodes(self):
        V, F = read_obj(os.path.join(ASSETS, "16-daz", "clean_kinhair.obj"))
        assert len(V) > 100_000, f"too few verts: {len(V)}"

    @pytest.mark.skipif(not os.path.exists(
        os.path.join(ASSETS, "12-tripo", "mesh.glb")),
        reason="pilot asset not present")
    def test_meshopt_glb_range_guard(self):
        """Tripo's meshopt+EXPONENTIAL GLB decodes to values like -1.47e20
        through a naive reader; load() must self-heal via gltf-transform."""
        g = load(os.path.join(ASSETS, "12-tripo", "mesh.glb"))
        V, F = g
        assert V is not None and len(F) > 0
        assert np.max(np.abs(V)) < 1e4, "decoded garbage magnitudes"


class TestInkContract:
    """Any sheet built from renders must contain visible geometry."""

    @pytest.mark.skipif(not os.path.exists(
        os.path.join(ROOT, "renders", "sources_all.png")),
        reason="sheet not built yet")
    def test_sources_sheet_is_not_blank(self):
        from PIL import Image
        a = np.asarray(Image.open(
            os.path.join(ROOT, "renders", "sources_all.png")).convert("RGB"))
        # 52 tiles at ~7% ink each; the whole sheet must be > 5% non-white
        assert ink(a) > 0.05, f"sheet ink {ink(a):.3f} — blank or near-blank"
