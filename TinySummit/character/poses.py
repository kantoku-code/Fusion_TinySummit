# Fusion360API Python module
"""登山家の関節角 (ポーズ) を定義する。"""

from __future__ import annotations

import math

from ..core.vec import clamp01, smoothstep


def pose(mode: str, t: float, phase: float, k: float) -> dict:
    """関節角 (rad)。正の角度で手足が前 (+Y) へ振れ、neck は正で上を向く。

    draw_flag モードでは phase は歩行位相ではなく進行度 u (0..1) として使う。
    wave モードは追加キー shR_side (右腕の横振り) を含む。
    surprise は両腕を上げて驚く姿勢、run は walk より振りの大きい走り。
    """
    a = {"hipL": 0.0, "hipR": 0.0, "shL": 0.0, "shR": 0.0, "neck": 0.0}
    if mode == "walk":
        s = math.sin(phase)
        a.update(
            hipL=0.5 * s, hipR=-0.5 * s, shL=-0.45 * s + 1.4 * k, shR=0.45 * s + 1.4 * k
        )
    elif mode == "ready":
        a["neck"] = 0.35
    elif mode == "plant":
        a.update(shR=1.6, shL=1.2)
    elif mode == "climb":
        sn = math.sin(phase)
        a.update(
            shL=2.7 + 0.3 * sn,
            shR=2.7 - 0.3 * sn,
            hipL=0.15 - 0.15 * sn,
            hipR=0.15 + 0.15 * sn,
            neck=0.3,
        )
    elif mode == "celebrate":
        w = 0.15 * math.sin(8.0 * t)
        a.update(shL=2.95 + w, shR=2.95 - w, neck=0.2)
    elif mode == "hike":
        s = math.sin(phase)
        a.update(
            hipL=0.4 * s, hipR=-0.4 * s, shL=0.3 - 0.3 * s, shR=0.3 + 0.3 * s, neck=0.1
        )
    elif mode == "scramble":
        s = math.sin(phase)
        a.update(
            hipL=0.5 - 0.35 * s,
            hipR=0.5 + 0.35 * s,
            shL=1.2 + 0.5 * s,
            shR=1.2 - 0.5 * s,
            neck=0.5,
        )
    elif mode == "rest":
        a.update(shL=0.1, shR=0.1, neck=-0.3 + 0.05 * math.sin(2.0 * math.pi * 0.8 * t))
    elif mode == "sit":
        a.update(hipL=1.5, hipR=1.5, shL=0.3, shR=0.3)
    elif mode == "drink":
        a.update(hipL=1.5, hipR=1.5, shL=0.3, shR=2.0, neck=0.35)
    elif mode == "draw_flag":
        u = clamp01(phase)
        if u < 0.45:
            sh_r = -1.0 * smoothstep(u / 0.45)
        else:
            sh_r = -1.0 + 2.6 * smoothstep((u - 0.45) / 0.55)
        a.update(shR=sh_r, shL=1.2 * smoothstep(u), neck=0.0)
    elif mode == "idle":
        a.update(shL=0.05, shR=0.05, neck=0.08 * math.sin(1.5 * t))
    elif mode == "wave":
        a.update(
            shR=2.7,
            shL=0.1,
            neck=0.15,
            shR_side=0.15 + 0.35 * math.sin(2.0 * math.pi * 2.0 * t),
        )
    elif mode == "surprise":
        w = 0.1 * math.sin(20.0 * t)
        a.update(shL=2.5 + w, shR=2.5 - w, neck=0.4, hipL=0.2, hipR=0.2)
    elif mode == "run":
        s = math.sin(phase)
        a.update(hipL=0.8 * s, hipR=-0.8 * s, shL=-0.8 * s, shR=0.8 * s, neck=0.1)
    return a


def pose_lerp(a: dict, b: dict, c: float) -> dict:
    """2 つのポーズを係数 c で線形補間する。"""
    out = {}
    for k in {**a, **b}:
        x = a.get(k, 0.0)
        out[k] = x + (b.get(k, 0.0) - x) * c
    return out
