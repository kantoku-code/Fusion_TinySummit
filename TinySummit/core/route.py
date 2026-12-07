# Fusion360API Python module
"""メッシュから山頂までの登山経路を計画する純粋ロジックを定義する。"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .. import config
from .air import air_links, build_track_points, merge_air_sections
from .mesh import (
    build_adjacency,
    edge_stats,
    stitch_bodies,
    stitch_boundaries,
    vertex_normals,
    vertex_tris,
)
from .pathfinder import astar, connected_component, pick_starts, pick_summit
from .raycast import TriGrid
from .track import Track, is_air, laplacian_smooth, reproject, resample, rope_sections
from .vec import Tri, Vec, v_dot, v_len, v_sub


@dataclass
class MountainMesh:
    """統合済みの山メッシュ (頂点、三角形、所有ボディ index、対角長) を保持する。"""

    verts: list[Vec]
    tris: list[Tri]
    owner: list[int]
    diag: float
    branches: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)


@dataclass
class RoutePlan:
    """登山経路の計画結果を保持する。"""

    verts: list[Vec]
    tris: list[Tri]
    vtris: list[list[int]]
    normals: list[Vec]
    path: list[int]
    start: int
    summit: int
    pts: list[Vec]
    pn: list[Vec]
    track: Track
    sections: list[tuple]
    H: float
    elevation: float
    stats: dict[str, object]
    occluder: TriGrid | None = None  # カメラの遮蔽判定用

    def snap(self, p: Vec) -> Vec:
        """点を経路終端付近の表面へ再投影して返す。"""
        return reproject([p], self.path[-1:], self.verts, self.tris, self.vtris)[0][0]


@dataclass
class WaveSpot:
    """経路が無いときに登山家が手を振る地点 (表面上の位置・法線・登山家の高さ)。"""

    pos: Vec
    normal: Vec
    H: float


def wave_spot(
    mesh: MountainMesh,
    eye: Vec,
    size_ratio: float,
    start_point: Vec | None = None,
) -> WaveSpot | None:
    """出発点付近の頂点を手を振る地点として返す。頂点が無ければ None。"""
    verts = mesh.verts
    if not verts or not mesh.tris:
        return None
    normals = vertex_normals(verts, mesh.tris)
    if start_point is not None:
        idx = min(range(len(verts)), key=lambda i: v_len(v_sub(verts[i], start_point)))
    else:
        all_idx = range(len(verts))
        up = [i for i in all_idx if normals[i][2] > 0.3]
        facing = [i for i in up if v_dot(normals[i], v_sub(eye, verts[i])) > 0]
        cand = facing or up or list(all_idx)
        idx = min(
            cand, key=lambda i: (verts[i][2], v_len(v_sub(verts[i], eye)))
        )
    n = normals[idx]
    if v_len(n) < 1e-12:
        n = (0.0, 0.0, 1.0)
    return WaveSpot(verts[idx], n, mesh.diag * size_ratio)


def _search_auto(
    mesh: MountainMesh,
    normals: list[Vec],
    adj: list,
    eye: Vec,
    summit: int,
    tick: Callable[[], None],
) -> tuple[int, list[int]] | None:
    """視点から出発点候補を選び、山頂までの (start, path) を返す。無ければ None。"""
    verts = mesh.verts
    comp = connected_component(adj, summit)
    starts = [s for s in pick_starts(verts, normals, eye, comp, 5) if s != summit][
        : config.MAX_START_TRIES
    ]
    tick()
    for s in starts:
        path = astar(verts, normals, adj, s, summit, config.SEARCH_TIMEOUT, tick)
        if path:
            return s, path
    return None


def _pierces(grid: TriGrid, p: Vec, q: Vec) -> bool:
    """線分 pq が両端付近を除いてメッシュを貫くか判定する。"""
    h = grid.first_hit(p, q, 1e-3)
    return h is not None and h < 1.0 - 1e-3


def plan_route(
    mesh: MountainMesh,
    eye: Vec,
    size_ratio: float,
    tick: Callable[[], None],
    start_point: Vec | None = None,
) -> RoutePlan | None:
    """山頂までの経路を計画する。経路が無ければ None を返す。"""
    verts, tris = mesh.verts, mesh.tris
    if not verts or not tris:
        return None
    tick()
    normals = vertex_normals(verts, tris)
    adj = build_adjacency(len(verts), tris)
    max_e, mean_e = edge_stats(verts, tris)
    radius = config.STITCH_RATIO * mean_e
    stitched = stitch_boundaries(verts, tris, adj, radius)
    cross_links = stitch_bodies(verts, adj, mesh.owner, radius)
    vtri = vertex_tris(len(verts), tris)
    tick()

    H = mesh.diag * size_ratio
    summit = pick_summit(verts, mesh.diag)
    occluder = TriGrid(verts, tris, H, tick)
    tick()
    air: set = set()
    t1 = time.perf_counter()
    if start_point is None:
        found = _search_auto(mesh, normals, adj, eye, summit, tick)
        if found is None:
            return None
        start, path = found
        raw = [verts[i] for i in path]
        pts = resample(raw, H / 3.0)
        pts = laplacian_smooth(pts, 2, 0.5)
        pts, pn = reproject(pts, path, verts, tris, vtri)
        spans: list = []
    else:
        air = air_links(
            verts,
            normals,
            tris,
            adj,
            tick,
            blocked=lambda p, q: _pierces(occluder, p, q),
        )
        start = min(
            range(len(verts)),
            key=lambda i: v_len(v_sub(verts[i], start_point)),
        )
        if start == summit:
            return None
        tick()
        path = astar(
            verts, normals, adj, start, summit, config.SEARCH_TIMEOUT, tick, air=air
        )
        if not path:
            return None
        tick()
        pts, pn, spans = build_track_points(path, air, verts, tris, vtri, normals, H)
    t_astar = time.perf_counter() - t1
    tick()
    track = Track(pts, pn, H)
    steep = rope_sections(track, H) if config.ROPE_ENABLED else []
    sections = merge_air_sections(track, steep, spans, H) if spans else steep
    tick()

    zmin = min(v[2] for v in verts)
    return RoutePlan(
        verts=verts,
        tris=tris,
        vtris=vtri,
        normals=normals,
        path=path,
        start=start,
        summit=summit,
        pts=pts,
        pn=pn,
        track=track,
        sections=sections,
        H=H,
        elevation=verts[summit][2] - zmin,
        stats={
            "n_verts": len(verts),
            "n_tris": len(tris),
            "max_e": max_e,
            "mean_e": mean_e,
            "stitched": stitched,
            "cross_links": cross_links,
            "t_astar": t_astar,
            "n_raw": len(path),
            "n_pts": len(pts),
            "branch": ":".join(mesh.branches),
            "air_links": len(air) // 2,
            "air_sections": sum(1 for sec in sections if is_air(sec)),
        },
        occluder=occluder,
    )
