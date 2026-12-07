# Fusion360API Python module
"""経路の後処理、Track、ロープ区間検出を検証する。"""

from __future__ import annotations

import math
import unittest

import _support

from TinySummit.core import mesh, pathfinder, track
from TinySummit.core.vec import v_len, v_sub


def _prof(angs: list, ds: float = 0.25, dz: float = 0.0) -> track.Track:
    """角度 (度) のリストから法線を傾けたトラックを作る。"""
    pts = [(i * ds, 0.0, i * dz) for i in range(len(angs))]
    nr = [(math.sin(math.radians(a)), 0.0, math.cos(math.radians(a))) for a in angs]
    return track.Track(pts, nr, 1.0)


class PathPostTest(unittest.TestCase):
    """経路の再サンプル・平滑化・再投影とトラック化を検証する。"""

    def test_resample_smooth_reproject_track(self) -> None:
        verts, tris = mesh.merge_mesh(_support.synthetic_mountain(), 1e-6)
        normals = mesh.vertex_normals(verts, tris)
        adj = mesh.build_adjacency(len(verts), tris)
        vtri = mesh.vertex_tris(len(verts), tris)
        summit = pathfinder.pick_summit(verts, v_len((7.0, 7.0, 4.0)))
        comp = pathfinder.connected_component(adj, summit)
        start = pathfinder.pick_starts(verts, normals, (20.0, -20.0, 10.0), comp, 5)[0]
        path = pathfinder.astar(verts, normals, adj, start, summit, 5.0)
        assert path
        raw = [verts[i] for i in path]
        pts = track.laplacian_smooth(track.resample(raw, 0.4), 2, 0.5)
        self.assertEqual(pts[0], raw[0])
        self.assertLess(v_len(v_sub(pts[-1], raw[-1])), 1e-9)
        rp, rn = track.reproject(pts, path, verts, tris, vtri)
        for p in rp:
            d = min(
                v_len(v_sub(track.closest_on_tri(p, verts[a], verts[b], verts[c]), p))
                for a, b, c in tris
            )
            self.assertLess(d, 1e-6)
        tr = track.Track(rp, rn, 0.3)
        _, tan, nrm, k = tr.sample(tr.length * 0.5)
        self.assertLess(abs(v_len(tan) - 1.0), 1e-9)
        self.assertLess(abs(v_len(nrm) - 1.0), 1e-9)
        self.assertTrue(0.0 <= k <= 1.0)
        self.assertLess(abs(track.path_length(rp) - tr.length), 1e-9)

    def test_closest_on_tri(self) -> None:
        a, b, c = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
        cases = [
            ((0.2, 0.2, 1.0), (0.2, 0.2, 0.0)),
            ((2.0, 0.0, 0.0), b),
            ((0.5, -1.0, 0.0), (0.5, 0.0, 0.0)),
            ((-1.0, -1.0, 0.0), a),
            ((1.0, 1.0, 0.0), (0.5, 0.5, 0.0)),
            ((-1.0, 3.0, 0.0), c),
        ]
        for p, want in cases:
            got = track.closest_on_tri(p, a, b, c)
            self.assertLess(v_len(v_sub(got, want)), 1e-9, (p, got, want))

    def test_track_offset_docstring_matches_code(self) -> None:
        self.assertAlmostEqual(
            track.Track([(0, 0, 0), (1, 0, 0)], [(0, 0, 1)] * 2, 2.0).offset, 0.08
        )
        self.assertIn("0.04*H", track.Track.__doc__ or "")


class RopeSectionsTest(unittest.TestCase):
    """rope_sections のロープ区間の検出を検証する。"""

    def test_sections(self) -> None:
        secs = track.rope_sections(_prof([0] * 10 + [90] * 10 + [0] * 10), 1.0)
        self.assertEqual(len(secs), 1)
        self.assertGreaterEqual(secs[0][1] - secs[0][0], 2.0)
        self.assertEqual(
            track.rope_sections(_prof([0] * 10 + [90] * 2 + [0] * 10), 1.0), []
        )
        n = len(
            track.rope_sections(
                _prof([0] * 5 + [90] * 8 + [0] * 2 + [90] * 8 + [0] * 5), 1.0
            )
        )
        self.assertEqual(n, 1)
        n = len(
            track.rope_sections(
                _prof([0] * 5 + [90] * 8 + [0] * 8 + [90] * 8 + [0] * 5), 1.0
            )
        )
        self.assertEqual(n, 2)
        n = len(
            track.rope_sections(_prof([0] * 5 + [90] * 8 + [60, 66] * 8 + [0] * 5), 1.0)
        )
        self.assertEqual(n, 1)
        self.assertEqual(track.rope_sections(_prof([60, 64] * 12), 1.0), [])

    def test_ascending(self) -> None:
        up = track.rope_sections(_prof([0] * 4 + [90] * 10 + [0] * 4, dz=0.1), 1.0)
        down = track.rope_sections(_prof([0] * 4 + [90] * 10 + [0] * 4, dz=-0.1), 1.0)
        self.assertIs(up[0][2], True)
        self.assertIs(down[0][2], False)

    def test_rope_polyline_outside_surface(self) -> None:
        wall = track.Track(
            [(0.0, 0.0, i * 0.25) for i in range(12)], [(1.0, 0.0, 0.0)] * 12, 1.0
        )
        pts = track.rope_polyline(wall, 0.2, 2.5, 1.0)
        self.assertTrue(pts)
        for p in pts:
            self.assertLess(abs(p[0] - 0.08), 1e-9)
        self.assertEqual(track.rope_polyline(wall, 1.0, 1.0, 1.0), [])


if __name__ == "__main__":
    unittest.main()
