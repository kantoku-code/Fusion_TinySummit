# Fusion360API Python module
"""ロープ区間を含む登攀スケジュールとロープ形状を定義する。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..config import (
    BEAR_FLEE_SPEED,
    ROPE_SPEED,
    T_BEAR_FLEE,
    T_BEAR_SURPRISE,
    T_COFFEE,
    T_FLOWER,
    T_REST,
    T_ROPE_SETUP,
    T_ROPE_STOW,
    SNOW_SPEED,
    T_SNOW,
)
from ..core.track import Track, is_air, rope_polyline
from ..core.vec import Vec, smoothstep, v_add, v_scale

Seg = tuple[str, float, float, float, float, int]  # (kind, t0, t1, s0, s1, sec)

_EVENT_DT = {  # 位置固定イベントの所要時間 (snow は歩行の一部なので別扱い)
    "snow": T_SNOW,
    "bear": T_BEAR_SURPRISE + T_BEAR_FLEE + T_BEAR_FLEE * BEAR_FLEE_SPEED,
    "flower": T_FLOWER,
}


def move_speed(
    track_len: float, sections: list, duration: float, speed: float | None = None
) -> float:
    """歩行換算の移動速度 v (弧長/秒)。標準時間は speed での所要時間で duration を上限とする。"""
    l_rope = sum(b - a for a, b, *_ in sections)
    l_walk = max(0.0, track_len - l_rope)
    base = l_walk + l_rope / ROPE_SPEED  # 歩行換算の移動距離
    t_move = duration if speed is None or speed <= 0.0 else min(duration, base / speed)
    v = base / t_move if t_move > 1e-12 else 0.0
    return v if v >= 1e-12 else 1.0


def build_schedule(
    track_len: float,
    sections: list,
    duration: float,
    speed: float | None = None,
    events: list[tuple[str, float]] | None = None,
) -> list:
    """[(kind, t0, t1, s0, s1, sec)]。

    kind: walk / rope_setup / rope / rope_snow / rope_stow / rest / coffee / snow / bear / flower
    (sec は区間 index、walk・coffee・rest・snow・bear・flower は -1)。
    各 rope_stow の直後は位置固定で休む: 壁を降りた後は rest (T_REST、立ったまま)、
    壁を登った後と空中区間の後は coffee (T_COFFEE、座ってコーヒー)。
    events は [(kind, s)] で、s が「どのロープ区間にも含まれない歩行範囲の内部 (端点を除く)」のものだけ有効
    (無効なものは無視し、時間も増やさない)。s の昇順に歩行を分割して挿入する:
    snow は速度 SNOW_SPEED*v で歩きながら T_SNOW の間 (弧長 s..s+T_SNOW*SNOW_SPEED*v、次の境界で切る。
    切ったら時間も短縮)、bear は位置固定で T_BEAR_SURPRISE + T_BEAR_FLEE + T_BEAR_FLEE*BEAR_FLEE_SPEED
    (戻りは等倍で逃げた距離を歩く)、flower は位置固定で T_FLOWER。
    snow だけは、s がロープ区間の内部 (端点を除く) にあっても有効で、その区間の rope を分割して
    rope_snow (同じ sec、速度 SNOW_SPEED*v*ROPE_SPEED で T_SNOW の間、区間末端で切る) を挟む。
    ロープ区間 1 つにつき rope_snow は最初の 1 つだけ有効。
    移動 (歩行 + ロープ登攀) の標準時間は、歩行速度 speed での所要時間とし、duration を上限とする
    (長い経路ではそのときだけ速める)。speed 省略時は標準時間 = duration。
    rope_setup・rope_stow・rest・coffee・bear・flower の固定時間は標準時間に上乗せする。
    snow / rope_snow は遅く動く分だけ T_SNOW*(1-SNOW_SPEED) 総時間が増える。
    """
    v = move_speed(track_len, sections, duration, speed)
    evs = sorted(
        (
            (k, s)
            for k, s in events or []
            if k in _EVENT_DT
            and 1e-9 < s < track_len - 1e-9
            and not any(a - 1e-9 <= s <= b + 1e-9 for a, b, *_ in sections)
        ),
        key=lambda e: e[1],
    )
    rope_snow: dict[int, float] = {}  # 区間 index -> 雪の開始弧長
    for k, s in sorted(events or [], key=lambda e: e[1]):
        if k != "snow":
            continue
        for i, (a, b, *_) in enumerate(sections):
            if a + 1e-9 < s < b - 1e-9 and i not in rope_snow:
                rope_snow[i] = s
    sched: list = []
    t = cur = 0.0

    def add(kind: str, dt: float, s0: float, s1: float, sec: int) -> None:
        """区間 (種別・時刻・弧長範囲・ロープ区間番号) をスケジュールへ追加して時刻を進める。"""
        nonlocal t
        sched.append((kind, t, t + dt, s0, s1, sec))
        t += dt

    def walk(s0: float, s1: float) -> None:
        """弧長 s0 から s1 まで歩く区間を追加する。"""
        if s1 - s0 > 1e-9:
            add("walk", (s1 - s0) / v, s0, s1, -1)

    def walk_to(s1: float) -> None:
        """弧長 s1 まで、途中のイベントを挟みながら歩く区間を追加する。"""
        nonlocal cur
        while evs and evs[0][1] <= cur:  # snow に飲み込まれた・重複したイベントは捨てる
            evs.pop(0)
        while evs and evs[0][1] < s1:
            kind, s = evs.pop(0)
            walk(cur, s)
            cur = s
            if kind == "snow":
                s2 = min(s + T_SNOW * SNOW_SPEED * v, s1)
                add("snow", (s2 - s) / (SNOW_SPEED * v), s, s2, -1)
                cur = s2
            else:
                add(kind, _EVENT_DT[kind], s, s, -1)
            while evs and evs[0][1] <= cur:
                evs.pop(0)
        walk(cur, s1)
        cur = s1

    for i, (a, b, *_) in enumerate(sections):
        walk_to(a)
        add("rope_setup", T_ROPE_SETUP, a, a, i)
        vr = v * ROPE_SPEED
        if i in rope_snow:
            s = rope_snow[i]
            s2 = min(s + T_SNOW * SNOW_SPEED * vr, b)
            add("rope", (s - a) / vr, a, s, i)
            add("rope_snow", (s2 - s) / (SNOW_SPEED * vr), s, s2, i)
            if b - s2 > 1e-9:
                add("rope", (b - s2) / vr, s2, b, i)
        else:
            add("rope", (b - a) / vr, a, b, i)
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
