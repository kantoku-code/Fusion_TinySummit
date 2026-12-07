# Fusion360API Python module
"""歩行中のランダムイベント (雪・熊・花) の選択と幾何配置を定義する (adsk 非依存)。"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field

from ..config import (
    BEAR_FLEE_SPEED,
    EVENT_GAP_H,
    EVENT_PROB,
    ROPE_SPEED,
    SCRAMBLE_DEG,
    SNOW_COUNT,
    SNOW_SPEED,
    T_BEAR_FLEE,
    T_SNOW,
    UP,
)
from ..core.track import Track
from ..core.vec import Vec, v_add, v_cross, v_dot, v_len, v_norm, v_scale, v_sub

EVENT_KINDS = ("snow", "bear", "flower")

_TRIES = 30  # 種類ごとの配置試行回数
_FLEE_POINTS = 6  # 逃げる経路の点数
_LOS_END = 0.95  # 視線がここまで遮られなければ「見える」

Hit = Callable[[Vec, Vec], "float | None"]


def free_ranges(track: Track, sections: list, H: float) -> list[tuple[float, float]]:
    """イベントを置ける弧長範囲。経路両端 2H とロープ区間の ±H を除く。"""
    L = track.length
    if L <= 0:
        return []
    cuts = [(0.0, 2.0 * H), (L - 2.0 * H, L)] + [
        (a - H, b + H) for a, b, *_ in sections
    ]
    pieces = [(0.0, L)]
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
    return [(a, b) for a, b in pieces if b - a > 1e-9]


def _slope_deg(track: Track, s: float) -> float:
    """経路上の弧長 s での斜面角 (度) を返す。"""
    return 90.0 * track.sample(s)[3]


def pick_events(
    track: Track,
    sections: list,
    H: float,
    v: float,
    rng: random.Random,
    force: bool,
    prob: float = EVENT_PROB,
) -> list[tuple[str, float]]:
    """起こすイベントを選び [(kind, s)] を s の昇順で返す。置けない種類は捨てる。

    snow は歩行範囲に加えてロープ区間の内部 (ロープ登攀中) にも置ける。
    """
    kinds = [k for k in EVENT_KINDS if force or rng.random() < prob]
    rng.shuffle(kinds)
    ranges = free_ranges(track, sections, H)
    gap = EVENT_GAP_H * H
    span_snow = T_SNOW * SNOW_SPEED * v
    span_rope = span_snow * ROPE_SPEED
    taken: list[tuple[float, float]] = []  # 配置済みの占有区間
    out: list[tuple[str, float]] = []
    for kind in kinds:
        # (lo, hi, span): 開始弧長 s の範囲と占有長
        if kind == "snow":
            cands = [
                (a, b - span_snow, span_snow) for a, b in ranges if b - a >= span_snow
            ]
            cands += [
                (a + 1e-6, b - span_rope, span_rope)
                for a, b, *_ in sections
                if b - a >= span_rope + 2e-6
            ]
        else:
            cands = [(a, b, 0.0) for a, b in ranges]
        if not cands:
            continue
        for need_gentle in (True, False) if kind != "snow" else (False,):
            found: float | None = None
            for _ in range(_TRIES):
                lo, hi, span = rng.choice(cands)
                s = rng.uniform(lo, hi)
                if any(s < e1 + gap and s + span > e0 - gap for e0, e1 in taken):
                    continue
                if need_gentle and _slope_deg(track, s) >= SCRAMBLE_DEG:
                    continue
                found = s
                break
            if found is not None:
                taken.append((found, found + span))  # span は最後に選んだ候補のもの
                out.append((kind, found))
                break
    return sorted(out, key=lambda e: e[1])


@dataclass
class EventGeom:
    """1 イベントの描画用幾何。t0..t1 はスケジュール時刻、s は発生弧長。"""

    kind: str
    t0: float
    t1: float
    s: float
    bear_pos: Vec | None = None
    bear_fwd: Vec | None = None  # 熊が向く水平単位ベクトル (登山者の方向)
    flee: list[Vec] = field(default_factory=list)  # 先頭は経路上の位置
    flower_pos: Vec | None = None


def ground(p: Vec, H: float, hit: Hit | None) -> Vec | None:
    """p の真上 3H から真下 3H の鉛直線分と地形の交点を返す。無ければ None。"""
    if hit is None:
        return None
    a = v_add(p, v_scale(UP, 3.0 * H))
    b = v_sub(p, v_scale(UP, 3.0 * H))
    t = hit(a, b)
    if t is None:
        return None
    return v_add(a, v_scale(v_sub(b, a), t))


def _horizontal(v: Vec, fallback: Vec) -> Vec:
    """v の水平成分を正規化して返す。退化していれば fallback を返す。"""
    h = v_norm((v[0], v[1], 0.0))
    return h if v_len(h) > 1e-9 else fallback


def _pick_bear(pos: Vec, fwd: Vec, right: Vec, H: float, hit: Hit | None) -> Vec | None:
    """見通しの利く熊の位置を候補順に探す。無ければ None。"""
    if hit is None:
        return None
    head = v_add(pos, v_scale(UP, 0.9 * H))
    ahead = v_add(pos, v_scale(fwd, 3.0 * H))
    for cand in (
        v_add(ahead, v_scale(right, 1.5 * H)),
        v_add(ahead, v_scale(right, -1.5 * H)),
        ahead,
        v_add(pos, v_scale(right, 2.5 * H)),
        v_add(pos, v_scale(right, -2.5 * H)),
    ):
        g = ground(cand, H, hit)
        if g is None:
            continue
        t = hit(head, v_add(g, v_scale(UP, 0.4 * H)))
        if t is None or t > _LOS_END:
            return g
    return None


def _flee_path(
    track: Track,
    s: float,
    pos: Vec,
    d0: Vec,
    side_sign: float,
    right: Vec,
    fwd: Vec,
    H: float,
    hit: Hit | None,
    v: float,
) -> list[Vec]:
    """熊から離れる経路 (_FLEE_POINTS 点、先頭は pos)。"""
    dist = BEAR_FLEE_SPEED * v * T_BEAR_FLEE
    n = _FLEE_POINTS - 1
    if hit is None:
        return [v_add(pos, v_scale(d0, dist * i / n)) for i in range(_FLEE_POINTS)]
    opp = _horizontal(v_sub(v_scale(right, side_sign), v_scale(fwd, 0.3)), d0)
    for d, dd in ((d0, dist), (d0, 0.6 * dist), (opp, dist), (opp, 0.6 * dist)):
        pts = [pos]
        for i in range(1, _FLEE_POINTS):
            g = ground(v_add(pos, v_scale(d, dd * i / n)), H, hit)
            if g is None:
                break
            pts.append(g)
        else:
            return pts
    return [track.sample(max(0.0, s - dist * i / n))[0] for i in range(_FLEE_POINTS)]


def place_events(
    track: Track, schedule: list, H: float, hit: Hit | None = None, v: float = 1.0
) -> list[EventGeom]:
    """スケジュール中の snow / rope_snow / bear / flower セグメントごとに EventGeom を作る。

    rope_snow (ロープ登攀中の雪) も kind "snow" の EventGeom にする。
    """
    out: list[EventGeom] = []
    L = track.length
    for kind, t0, t1, s0, *_ in schedule:
        if kind == "rope_snow":
            kind = "snow"
        if kind not in EVENT_KINDS:
            continue
        ev = EventGeom(kind, t0, t1, s0)
        out.append(ev)
        if kind == "snow":
            continue
        pos, tan, _nrm, _k = track.sample(s0)
        fwd = _horizontal(tan, (0.0, 1.0, 0.0))
        right = v_cross(fwd, UP)
        if kind == "flower":
            ev.flower_pos = ground(v_add(pos, v_scale(right, 0.35 * H)), H, hit) or pos
            continue
        bear = _pick_bear(pos, fwd, right, H, hit)
        if bear is None:
            bear = track.sample(min(L, s0 + 3.0 * H))[0]
        ev.bear_pos = bear
        ev.bear_fwd = _horizontal(v_sub(pos, bear), v_scale(fwd, -1.0))
        side = v_dot(v_sub(bear, pos), right)
        sign = -1.0 if side > 0 else (1.0 if side < 0 else -1.0)
        # side>0 (熊が右) なら左へ逃げる。side==0 は -right
        d0 = _horizontal(
            v_sub(v_scale(right, sign), v_scale(fwd, 0.3)), v_scale(fwd, -1.0)
        )
        ev.flee = _flee_path(track, s0, pos, d0, -sign, right, fwd, H, hit, v)
    return out


def snow_table(
    seed: int, n: int = SNOW_COUNT
) -> list[tuple[float, float, float, float, float]]:
    """雪片ごとの (角度, 半径比, 高さ位相 0..1, 落下速度比 0.7..1.3, 揺れ位相)。"""
    rng = random.Random(seed)
    return [
        (
            rng.uniform(0.0, 2.0 * math.pi),
            math.sqrt(rng.random()),
            rng.random(),
            rng.uniform(0.7, 1.3),
            rng.uniform(0.0, 2.0 * math.pi),
        )
        for _ in range(n)
    ]


def snow_flakes(table: list, center: Vec, H: float, te: float) -> list[Vec]:
    """時刻 te の雪片位置。半径 2.5H・高さ 3H (center z の -0.5H..+2.5H) の円柱内を落ちて上へ戻る。"""
    cx, cy, cz = center
    height = 3.0 * H
    r_max = 2.4 * H  # 揺れ 0.1H を足しても半径 2.5H に収まる
    out: list[Vec] = []
    for ang, rr, ph, spd, sph in table:
        f = (ph - 0.8 * H * spd * te / height) % 1.0
        sway = 0.1 * H * math.sin(2.0 * math.pi * 0.7 * te + sph)
        out.append(
            (
                cx + r_max * rr * math.cos(ang) + sway,
                cy + r_max * rr * math.sin(ang),
                cz - 0.5 * H + height * f,
            )
        )
    return out
