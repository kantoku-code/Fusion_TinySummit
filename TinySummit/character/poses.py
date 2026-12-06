# Fusion360API Python module
"""登山家の関節角 (ポーズ) を定義する。"""

from __future__ import annotations

import math


def pose(mode: str, t: float, phase: float, k: float) -> dict:
    """関節角 (rad)。正の角度で手足が前 (+Y) へ振れ、neck は正で上を向く。"""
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
    return a


def pose_lerp(a: dict, b: dict, c: float) -> dict:
    """2 つのポーズを係数 c で線形補間する。"""
    return {k: a[k] + (b[k] - a[k]) * c for k in a}
