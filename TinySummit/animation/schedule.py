# Fusion360API Python module
"""ロープ区間を含む登攀スケジュールとロープ形状を定義する。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..config import ROPE_SPEED, T_ROPE_SETUP, T_ROPE_STOW
from ..core.track import Track, rope_polyline
from ..core.vec import Vec, smoothstep, v_add, v_scale

Seg = tuple[str, float, float, float, float, int]  # (kind, t0, t1, s0, s1, sec)


def build_schedule(track_len: float, sections: list, duration: float) -> list:
    """[(kind, t0, t1, s0, s1, sec)]。kind: walk / rope_setup / rope / rope_stow (sec は区間 index、walk は -1)。

    歩行速度 v は、全体の所要時間が duration になるよう解く (分母は最小 5 秒)。
    """
    n = len(sections)
    l_rope = sum(b - a for a, b, _ in sections)
    l_walk = max(0.0, track_len - l_rope)
    den = max(5.0, duration - n * (T_ROPE_SETUP + T_ROPE_STOW)) if n else duration
    v = (l_walk + l_rope / ROPE_SPEED) / den
    if v < 1e-12:
        v = 1.0
    sched: list = []
    t = cur = 0.0

    def add(kind: str, dt: float, s0: float, s1: float, sec: int) -> None:
        nonlocal t
        sched.append((kind, t, t + dt, s0, s1, sec))
        t += dt

    for i, (a, b, _) in enumerate(sections):
        if a - cur > 1e-9:
            add("walk", (a - cur) / v, cur, a, -1)
        add("rope_setup", T_ROPE_SETUP, a, a, i)
        add("rope", (b - a) / (v * ROPE_SPEED), a, b, i)
        add("rope_stow", T_ROPE_STOW, b, b, i)
        cur = b
    if track_len - cur > 1e-9:
        add("walk", (track_len - cur) / v, cur, track_len, -1)
    return sched


def sched_find(sched: list, t: float) -> tuple:
    """時刻 t を含むセグメントを返す。"""
    for seg in sched:
        if t < seg[2]:
            return seg
    return sched[-1]


def seg_state(seg: tuple, t: float) -> tuple:
    """セグメント内の (kind, s, u) を返す。"""
    kind, t0, t1, s0, s1 = seg[:5]
    u = max(0.0, min(1.0, (t - t0) / (t1 - t0))) if t1 > t0 else 1.0
    return kind, s0 + (s1 - s0) * u, u


def schedule_at(sched: list, t: float) -> tuple:
    """(kind, s, u): u はセグメント内の進行 0..1。"""
    if not sched:
        return "walk", 0.0, 1.0
    return seg_state(sched_find(sched, t), t)


@dataclass
class RopeFrame:
    """1 フレームに描くロープの形状 (line は 2 点未満なら非表示、piton が None なら非表示)。"""

    line: list[Vec]
    piton: Vec | None


def rope_shape(
    track: Track,
    sections: list,
    kind: str,
    u: float,
    sec: int,
    s_cur: float,
    hand: Vec,
    H: float,
) -> RopeFrame:
    """a1 update_rope が描くロープ線とピトンの位置を、描画なしで返す。"""
    s0, s1, asc = sections[sec]
    anchor, low = (s1, s0) if asc else (s0, s1)
    if kind == "rope_setup":
        e = smoothstep((u - 0.5) / 0.5)
    elif kind == "rope":
        e = 1.0
    else:
        e = 1.0 - smoothstep(u)
    piton: Vec | None = None
    if kind == "rope":
        pos, _, nrm, _ = track.sample(anchor)
        piton = v_add(pos, v_scale(nrm, 0.06 * H - track.offset))
    if e < 1e-3:
        return RopeFrame([], piton)
    d = anchor - s_cur
    s_h = s_cur + math.copysign(min(abs(d), 0.85 * H), d)  # 本線は手の高さから始める
    tail = rope_polyline(track, s_cur + (low - s_cur) * e, s_cur, H)
    main = rope_polyline(track, s_h, s_h + (anchor - s_h) * e, H)
    if not main and kind == "rope":
        p_, _, n_, _ = track.sample(anchor)
        main = [v_add(p_, v_scale(n_, 0.08 * H - track.offset))]
    return RopeFrame(tail + [hand] + main, piton)
