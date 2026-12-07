# Fusion360API Python module
"""ロープ区間を含む登攀スケジュールとロープ形状を定義する。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..config import (
    COFFEE_FLAT_LEN_H,
    HIKE_DEG,
    ROPE_SPEED,
    T_COFFEE,
    T_REST,
    T_ROPE_SETUP,
    T_ROPE_STOW,
)
from ..core.track import Track, is_air, rope_polyline
from ..core.vec import Vec, smoothstep, v_add, v_scale

Seg = tuple[str, float, float, float, float, int]  # (kind, t0, t1, s0, s1, sec)


def build_schedule(
    track_len: float,
    sections: list,
    duration: float,
    coffee_s: float | None = None,
    speed: float | None = None,
) -> list:
    """[(kind, t0, t1, s0, s1, sec)]。

    kind: walk / rope_setup / rope / rope_stow / rest / coffee (sec は区間 index、walk・coffee・rest は -1)。
    各 rope_stow の直後は位置固定で休む: 壁を降りた後は rest (T_REST、立ったまま)、
    壁を登った後と空中区間の後は coffee (T_COFFEE、座ってコーヒー)。さらに coffee_s が「どのロープ区間にも含まれない
    歩行範囲の内部 (端点を除く)」にあるときだけ有効で、その位置で歩行を分割して T_COFFEE 休む。
    無効な coffee_s は無視する (時間も差し引かない)。
    移動 (歩行 + ロープ登攀) の標準時間は、歩行速度 speed での所要時間とし、duration を上限とする
    (長い経路ではそのときだけ速める)。speed 省略時は標準時間 = duration。
    rope_setup・rope_stow・rest・coffee の固定時間は標準時間に上乗せする。
    """
    l_rope = sum(b - a for a, b, *_ in sections)
    l_walk = max(0.0, track_len - l_rope)
    if coffee_s is not None and not (
        1e-9 < coffee_s < track_len - 1e-9
        and not any(a - 1e-9 <= coffee_s <= b + 1e-9 for a, b, *_ in sections)
    ):
        coffee_s = None
    base = l_walk + l_rope / ROPE_SPEED  # 歩行換算の移動距離
    t_move = duration if speed is None or speed <= 0.0 else min(duration, base / speed)
    v = base / t_move if t_move > 1e-12 else 0.0
    if v < 1e-12:
        v = 1.0
    sched: list = []
    t = cur = 0.0

    def add(kind: str, dt: float, s0: float, s1: float, sec: int) -> None:
        nonlocal t
        sched.append((kind, t, t + dt, s0, s1, sec))
        t += dt

    def walk(s0: float, s1: float) -> None:
        if s1 - s0 > 1e-9:
            add("walk", (s1 - s0) / v, s0, s1, -1)

    def walk_to(s1: float) -> None:
        nonlocal cur, coffee_s
        if coffee_s is not None and cur < coffee_s < s1:
            walk(cur, coffee_s)
            add("coffee", T_COFFEE, coffee_s, coffee_s, -1)
            cur = coffee_s
            coffee_s = None
        walk(cur, s1)
        cur = s1

    for i, (a, b, *_) in enumerate(sections):
        walk_to(a)
        add("rope_setup", T_ROPE_SETUP, a, a, i)
        add("rope", (b - a) / (v * ROPE_SPEED), a, b, i)
        add("rope_stow", T_ROPE_STOW, b, b, i)
        if _wall_descent(sections[i]):
            add("rest", T_REST, b, b, -1)
        else:
            add("coffee", T_COFFEE, b, b, -1)
        cur = b
    walk_to(track_len)
    return sched


def _wall_descent(section: tuple) -> bool:
    """壁をロープで降りる区間 (空中区間でなく ascending が偽) か判定する。"""
    return not is_air(section) and len(section) > 2 and not section[2]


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


def _air_line(track: Track, sa: float, sb: float, H: float) -> list[Vec]:
    """経路上の弧長 sa..sb の位置 (たるみ線そのもの) を約 H/3 間隔で返す。2 点未満なら空。"""
    d = abs(sb - sa)
    if d < 1e-6:
        return []
    n = max(2, int(math.ceil(d / (H / 3.0))) + 1)
    return [track.sample(sa + (sb - sa) * i / (n - 1))[0] for i in range(n)]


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
    s0, s1, asc = sections[sec][:3]
    if is_air(sections[sec]):
        return _air_rope_shape(track, s0, s1, kind, u, H)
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


def _air_rope_shape(
    track: Track, s0: float, s1: float, kind: str, u: float, H: float
) -> RopeFrame:
    """空中区間のロープ: 経路点列そのものがたるんだロープ曲線。手の点は含めない。"""
    piton: Vec | None = None
    if kind == "rope_setup":
        sa, sb = s0, s0 + (s1 - s0) * smoothstep(u)
    elif kind == "rope":
        pos, _, nrm, _ = track.sample(s1)
        piton = v_add(pos, v_scale(nrm, 0.06 * H - track.offset))
        sa, sb = s0, s1
    else:
        sa, sb = s0 + (s1 - s0) * smoothstep(u), s1
    return RopeFrame(_air_line(track, sa, sb, H), piton)


def find_coffee_spot(track: Track, sections: list, H: float) -> float | None:
    """コーヒー休憩に適した弧長を返す (無ければ None)。

    斜面角が HIKE_DEG 未満で連続する区間から、全ロープ区間の ±H と経路両端 H を除き、
    長さ COFFEE_FLAT_LEN_H*H の休憩が収まる残りの中で、経路の 25〜75% 内かつ中央 (L/2) に最も近い点。
    """
    n, L = len(track.pts), track.length
    if n < 2 or L <= 0:
        return None
    flat = [
        math.degrees(math.acos(max(-1.0, min(1.0, track.normals[i][2])))) < HIKE_DEG
        for i in range(n)
    ]
    cuts = [(0.0, H), (L - H, L)] + [(a - H, b + H) for a, b, *_ in sections]
    half = COFFEE_FLAT_LEN_H * H / 2.0
    best: float | None = None
    i = 0
    while i < n:
        if not flat[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and flat[j + 1]:
            j += 1
        pieces = [(track.s[i], track.s[j])]
        for c0, c1 in cuts:
            nxt = []
            for a, b in pieces:
                if c1 <= a or c0 >= b:
                    nxt.append((a, b))
                    continue
                if c0 > a:
                    nxt.append((a, c0))
                if c1 < b:
                    nxt.append((c1, b))
            pieces = nxt
        for a, b in pieces:
            lo, hi = max(a + half, 0.25 * L), min(b - half, 0.75 * L)
            if lo > hi:
                continue
            c = min(max(L / 2.0, lo), hi)
            if best is None or abs(c - L / 2.0) < abs(best - L / 2.0):
                best = c
        i = j + 1
    return best
