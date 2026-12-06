# Fusion360API Python module
"""メッシュから山頂までの登山経路を計画する純粋ロジックを定義する。"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .. import config
from .mesh import (
    build_adjacency,
    edge_stats,
    stitch_bodies,
    stitch_boundaries,
    vertex_normals,
    vertex_tris,
)
from .pathfinder import astar, connected_component, pick_starts, pick_summit
from .track import Track, laplacian_smooth, reproject, resample, rope_sections
from .vec import Tri, Vec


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
    sections: list[tuple[float, float, bool]]
    H: float
    elevation: float
    stats: dict[str, object]

    def snap(self, p: Vec) -> Vec:
        """点を経路終端付近の表面へ再投影して返す。"""
        return reproject([p], self.path[-1:], self.verts, self.tris, self.vtris)[0][0]


def plan_route(
    mesh: MountainMesh,
    eye: Vec,
    size_ratio: float,
    tick: Callable[[], None],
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
    comp = connected_component(adj, summit)
    starts = [s for s in pick_starts(verts, normals, eye, comp, 5) if s != summit][
        : config.MAX_START_TRIES
    ]
    tick()

    t1 = time.perf_counter()
    path = None
    start = None
    for s in starts:
        path = astar(verts, normals, adj, s, summit, config.SEARCH_TIMEOUT, tick)
        if path:
            start = s
            break
    t_astar = time.perf_counter() - t1
    if not path or start is None:
        return None
    tick()

    raw = [verts[i] for i in path]
    pts = resample(raw, H / 3.0)
    pts = laplacian_smooth(pts, 2, 0.5)
    pts, pn = reproject(pts, path, verts, tris, vtri)
    track = Track(pts, pn, H)
    sections = rope_sections(track, H) if config.ROPE_ENABLED else []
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
        },
    )
