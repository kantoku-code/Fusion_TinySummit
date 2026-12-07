# Fusion360API Python module
"""登山家の形状データと各パーツの行列計算を定義する。"""

from __future__ import annotations

import math

from ..core.matrix import (
    M16,
    m_mul,
    m_rot_x,
    m_rot_y,
    m_rot_z,
    m_scale,
    m_trans,
)


def box(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float) -> tuple:
    """直方体 (中心, 寸法)。24 頂点 (非共有) / 12 三角形 / 面ごと法線。

    戻り値: (coords[flat], normals[flat], idx[flat])。
    """
    c = (cx, cy, cz)
    h = (sx / 2, sy / 2, sz / 2)
    coords: list = []
    normals: list = []
    idx: list = []
    for a in range(3):
        u, v = (a + 1) % 3, (a + 2) % 3
        for sign in (1, -1):
            corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            if sign < 0:
                corners.reverse()
            base = len(coords) // 3
            for cu, cv in corners:
                p = [c[0], c[1], c[2]]
                p[a] += sign * h[a]
                p[u] += cu * h[u]
                p[v] += cv * h[v]
                coords.extend(p)
                n = [0.0, 0.0, 0.0]
                n[a] = float(sign)
                normals.extend(n)
            idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return coords, normals, idx


def _spow(c: float, e: float) -> float:
    """sgn(c) * |c|^e。"""
    return math.copysign(abs(c) ** e, c) if c else 0.0


def rounded_box(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    e: float = 0.5,
    nu: int = 10,
    nv: int = 6,
) -> tuple:
    """角の丸い箱 (superellipsoid, 中心・寸法の bbox に内接)。頂点共有・滑らかな法線。

    e: 1 で楕円体、小さいほど箱に近い。nu: 経度分割、nv: 緯度分割。
    三角形数 = 2 * nu * (nv - 1)。極は bbox の上下端の中心。
    戻り値: (coords[flat], normals[flat], idx[flat])。
    """
    a, b, c = sx / 2, sy / 2, sz / 2
    coords: list = []
    normals: list = []

    def add(eta: float, om: float) -> None:
        ce, se = math.cos(eta), math.sin(eta)
        co, so = math.cos(om), math.sin(om)
        coords.extend(
            (
                cx + a * _spow(ce, e) * _spow(co, e),
                cy + b * _spow(ce, e) * _spow(so, e),
                cz + c * _spow(se, e),
            )
        )
        f = 2.0 - e
        n = (
            _spow(ce, f) * _spow(co, f) / a,
            _spow(ce, f) * _spow(so, f) / b,
            _spow(se, f) / c,
        )
        ln = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
        normals.extend((n[0] / ln, n[1] / ln, n[2] / ln))

    coords.extend((cx, cy, cz - c))  # 下極
    normals.extend((0.0, 0.0, -1.0))
    for r in range(1, nv):
        eta = -math.pi / 2 + math.pi * r / nv
        for k in range(nu):
            add(eta, 2.0 * math.pi * k / nu)
    top = len(coords) // 3
    coords.extend((cx, cy, cz + c))  # 上極
    normals.extend((0.0, 0.0, 1.0))

    def ring(r: int, k: int) -> int:
        return 1 + r * nu + k % nu

    idx: list = []
    for k in range(nu):
        idx.extend((0, ring(0, k + 1), ring(0, k)))
        for r in range(nv - 2):
            p, q = ring(r, k), ring(r, k + 1)
            s, t = ring(r + 1, k + 1), ring(r + 1, k)
            idx.extend((p, q, s, p, s, t))
        idx.extend((ring(nv - 2, k), ring(nv - 2, k + 1), top))
    return coords, normals, idx


JOINTS = {
    "root": (0.0, 0.0, 0.0),
    "hipL": (-0.09, 0.0, 0.35),
    "hipR": (0.09, 0.0, 0.35),
    "shL": (-0.19, 0.0, 0.64),
    "shR": (0.19, 0.0, 0.64),
    "neck": (0.0, 0.0, 0.68),
}

# (part, joint, color_key, [rounded_box(cx,cy,cz,sx,sy,sz, e, nu, nv)])
# 寸法は H=1 単位・休止姿勢のキャラ座標。e は丸み (1 で楕円体)、nu/nv は分割数。
CLIMBER = [
    ("legL", "hipL", "blue", [(-0.09, 0.0, 0.21, 0.12, 0.12, 0.28, 0.6, 8, 6)]),
    ("legR", "hipR", "blue", [(0.09, 0.0, 0.21, 0.12, 0.12, 0.28, 0.6, 8, 6)]),
    ("bootL", "hipL", "boot", [(-0.09, 0.02, 0.035, 0.13, 0.17, 0.07, 0.45, 10, 6)]),
    ("bootR", "hipR", "boot", [(0.09, 0.02, 0.035, 0.13, 0.17, 0.07, 0.45, 10, 6)]),
    ("torso", "root", "orange", [(0.0, 0.0, 0.465, 0.30, 0.18, 0.33, 0.5, 12, 8)]),
    ("pack", "root", "brown", [(0.0, -0.15, 0.48, 0.22, 0.12, 0.26, 0.5, 10, 6)]),
    ("armL", "shL", "orange", [(-0.19, 0.0, 0.50, 0.08, 0.08, 0.28, 0.6, 8, 6)]),
    ("armR", "shR", "orange", [(0.19, 0.0, 0.50, 0.08, 0.08, 0.28, 0.6, 8, 6)]),
    ("head", "neck", "skin", [(0.0, 0.0, 0.83, 0.30, 0.30, 0.30, 0.8, 16, 10)]),
    (
        "helmet",
        "neck",
        "helmet",
        [
            (0.0, 0.0, 0.97, 0.34, 0.34, 0.22, 0.9, 16, 8),  # ドーム (頭に被せる)
            (0.0, 0.17, 0.915, 0.30, 0.10, 0.03, 0.5, 10, 4),  # つば
        ],
    ),
    (
        "face",
        "neck",
        "black",
        [  # 頭の曲面 (y≈0.14) に合わせる
            (-0.07, 0.137, 0.86, 0.05, 0.03, 0.06, 1.0, 8, 4),
            (0.07, 0.137, 0.86, 0.05, 0.03, 0.06, 1.0, 8, 4),
            (0.0, 0.137, 0.77, 0.10, 0.03, 0.03, 1.0, 8, 4),
        ],
    ),
]


def build_climber(H: float) -> list:
    """[(name, joint, color_key, coords, normals, idx)]。座標は関節ピボット基準・サイズ H。"""
    out = []
    for name, joint, ckey, boxes in CLIMBER:
        px, py, pz = JOINTS[joint]
        coords: list = []
        normals: list = []
        idx: list = []
        for cx, cy, cz, sx, sy, sz, e, nu, nv in boxes:
            c, n, i = rounded_box(
                (cx - px) * H,
                (cy - py) * H,
                (cz - pz) * H,
                sx * H,
                sy * H,
                sz * H,
                e,
                nu,
                nv,
            )
            base = len(coords) // 3
            coords += c
            normals += n
            idx += [base + q for q in i]
        out.append((name, joint, ckey, coords, normals, idx))
    return out


ARM_TIP = (
    0.0,
    0.0,
    -0.28,
)  # 右腕メッシュ (CLIMBER の armR) の先端、肩関節ローカル (H 単位)


def part_matrices(
    root_m: M16,
    angles: dict,
    bob: float,
    H: float,
    *,
    scale: float = 1.0,
    lean: float = 0.0,
    yaw: float = 0.0,
) -> dict:
    """part -> base * T(pivot*H) * Ry(side) * Rx(theta)。

    base = root * Rz(yaw) * S(scale) * T(0,0,bob) * Rx(-lean)。
    yaw / scale / lean が既定値 (0 / 1 / 0) のときはその因子を掛けない。
    side は angles["<joint>_side"] (関節の横振り, rad)。0 なら掛けない。
    scale は一様スケール (bob はスケール後の座標系で解釈される)。
    """
    base = root_m
    if yaw:
        base = m_mul(base, m_rot_z(yaw))
    if scale != 1.0:
        base = m_mul(base, m_scale(scale))
    base = m_mul(base, m_trans((0.0, 0.0, bob)))
    if lean:
        base = m_mul(base, m_rot_x(-lean))
    out = {}
    for name, joint, _, _ in CLIMBER:
        px, py, pz = JOINTS[joint]
        m = m_mul(base, m_trans((px * H, py * H, pz * H)))
        side = angles.get(joint + "_side", 0.0)
        if side:
            m = m_mul(m, m_rot_y(side))
        th = angles.get(joint, 0.0)
        out[name] = m_mul(m, m_rot_x(th)) if th else m
    return out
