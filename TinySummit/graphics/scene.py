# Fusion360API Python module
"""登山家・ロープ・旗・登頂記念テキストの CustomGraphics ビューと Scene を提供する。"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Any

import adsk.core as core
import adsk.fusion as fusion

from ..character.model import box, build_climber
from ..character.props import (
    FLAG_NORMALS,
    cloth_coords,
    cloth_indices,
    cloth_normal_indices,
    bear,
    coffee_cup,
    flag_pole,
    flower,
    snow_coords,
    snow_mesh,
)
from ..config import COLORS, TITLE_SIZE_H, UP
from ..core.matrix import M16, m_trans
from ..core.vec import ZERO, Vec, v_add, v_cross, v_norm, v_scale, v_sub
from ..messages import tr
from .primitives import add_part, apply_m, effect

if TYPE_CHECKING:
    from ..animation.camera_math import CameraFrame
    from ..animation.schedule import RopeFrame
    from ..animation.state_machine import FlagFrame, FrameOutput
    from ..config import Settings


class ClimberView:
    """メッシュは 1 回だけ作り、毎フレーム transform だけ更新する。"""

    def __init__(self, group: Any, H: float) -> None:
        """登山家の全パーツのメッシュを作成する。"""
        self.H = H
        cache: dict = {}
        self.meshes: dict = {}
        for name, joint, ckey, coords, normals, idx in build_climber(H):
            if ckey not in cache:
                cache[ckey] = effect(COLORS[ckey])
            self.meshes[name] = add_part(group, coords, normals, idx, cache[ckey])

    def set_parts(self, parts: dict[str, M16]) -> None:
        """パーツ名ごとの行列を適用する。"""
        for name, m in parts.items():
            apply_m(self.meshes[name], m)


class RopeView:
    """茶色のロープ (ライン) とピトン。点数が変わるため基本は作り直し、同数なら座標差し替えを試す。"""

    def __init__(self, group: Any, H: float) -> None:
        """ロープ用の色効果と状態を初期化する。"""
        self.group, self.H = group, H
        self.line = None
        self.n = 0
        self.piton = None
        self.fallbacks = 0
        self.eff = fusion.CustomGraphicsSolidColorEffect.create(
            core.Color.create(*COLORS["rope"], 255)
        )

    def _del_line(self) -> None:
        """ロープのラインを削除して参照を捨てる。"""
        if self.line is not None:
            try:
                self.line.deleteMe()
            except Exception:
                pass
        self.line, self.n = None, 0

    def set_line(self, pts: list) -> None:
        """ロープの折れ線を設定する (2 点未満なら削除)。"""
        if len(pts) < 2:
            self._del_line()
            return
        flat = [c for p in pts for c in p]
        if self.line is not None and len(pts) == self.n:
            try:
                self.line.coordinates = fusion.CustomGraphicsCoordinates.create(flat)
                return
            except Exception:
                self.fallbacks += 1
        self._del_line()
        try:
            ln = self.group.addLines(
                fusion.CustomGraphicsCoordinates.create(flat),
                list(range(len(pts))),
                True,
            )
            ln.color = self.eff
            ln.weight = 3
            self.line, self.n = ln, len(pts)
        except Exception:
            self.line, self.n = None, 0

    def show_piton(self, pos: Vec) -> None:
        """ピトンを表示する (既に表示中なら何もしない)。"""
        if self.piton is None:
            c, n, i = box(
                pos[0], pos[1], pos[2], 0.12 * self.H, 0.12 * self.H, 0.12 * self.H
            )
            self.piton = add_part(self.group, c, n, i, effect(COLORS["piton"]))

    def hide_piton(self) -> None:
        """ピトンを削除する。"""
        if self.piton is not None:
            try:
                self.piton.deleteMe()
            except Exception:
                pass
            self.piton = None

    def clear(self) -> None:
        """ロープとピトンを消す。"""
        self._del_line()
        self.hide_piton()

    def apply(self, frame: RopeFrame) -> None:
        """RopeFrame をロープ・ピトンへ反映する。"""
        self.set_line(frame.line)
        if frame.piton is None:
            self.hide_piton()
        else:
            self.show_piton(frame.piton)


class FlagView:
    """旗竿と布 (布は毎フレーム座標差し替え、拒否されたら作り直す)。"""

    def __init__(self, group: Any, H: float) -> None:
        """旗竿と布を作成する。"""
        self.group, self.H = group, H
        c, n, i = flag_pole(H)
        self.pole = add_part(group, c, n, i, effect(COLORS["pole"]))
        self.idx = cloth_indices()
        self.nidx = cloth_normal_indices()
        self.fallbacks = 0
        self.eff = fusion.CustomGraphicsSolidColorEffect.create(
            core.Color.create(*COLORS["flag"], 255)
        )
        self.cloth = self._add_cloth(0.0)

    def _add_cloth(self, t: float) -> Any:
        """時刻 t の形状の布メッシュを追加して返す。"""
        cg = fusion.CustomGraphicsCoordinates.create(cloth_coords(self.H, t))
        mesh = self.group.addMesh(cg, self.idx, FLAG_NORMALS, self.nidx)
        mesh.color = self.eff
        return mesh

    def update(self, t: float, m16: list) -> None:
        """布の形と旗全体の行列を更新する。"""
        try:
            self.cloth.coordinates = fusion.CustomGraphicsCoordinates.create(
                cloth_coords(self.H, t)
            )
        except Exception:  # 座標の差し替えが拒否されたら作り直す
            self.fallbacks += 1
            try:
                self.cloth.deleteMe()
            except Exception:
                pass
            self.cloth = self._add_cloth(t)
        apply_m(self.pole, m16)
        apply_m(self.cloth, m16)

    def apply(self, frame: FlagFrame) -> None:
        """FlagFrame を反映する。"""
        self.update(frame.t, frame.matrix)


class CupView:
    """コーヒーカップ。初めて行列が来た時に 1 回だけ作り、以後は transform と表示のみ更新する。"""

    def __init__(self, group: Any, H: float) -> None:
        """カップの状態を初期化する (メッシュは初回に作る)。"""
        self.group, self.H = group, H
        self.mesh = None
        self.visible = False

    def apply(self, m: M16 | None) -> None:
        """行列があれば表示して配置、None なら非表示にする。"""
        if m is None:
            if self.mesh is not None and self.visible:
                try:
                    self.mesh.isVisible = False
                except Exception:
                    pass
                self.visible = False
            return
        if self.mesh is None:
            self.mesh = add_part(self.group, *coffee_cup(self.H), effect(COLORS["mug"]))
            self.visible = True
        elif not self.visible:
            self.mesh.isVisible = True
            self.visible = True
        apply_m(self.mesh, m)


class SnowView:
    """雪片 (1 メッシュ)。座標は毎フレーム差し替え、拒否されたら作り直す。"""

    def __init__(self, group: Any, H: float) -> None:
        """雪片の状態を初期化する (メッシュは初回に作る)。"""
        self.group, self.H = group, H
        self.mesh = None
        self.visible = False
        self.fallbacks = 0

    def _create(self, points: list) -> None:
        """雪片メッシュを作成する。"""
        self.mesh = add_part(
            self.group, *snow_mesh(points, 0.06 * self.H), effect(COLORS["snow"])
        )

    def apply(self, points: list | None) -> None:
        """点があれば表示して配置、None なら非表示にする。"""
        if points is None:
            if self.mesh is not None and self.visible:
                try:
                    self.mesh.isVisible = False
                except Exception:
                    pass
                self.visible = False
            return
        if self.mesh is None:
            self._create(points)
            self.visible = True
            return
        try:
            self.mesh.coordinates = fusion.CustomGraphicsCoordinates.create(
                snow_coords(points, 0.06 * self.H)
            )
        except Exception:  # 座標の差し替えが拒否されたら作り直す
            self.fallbacks += 1
            try:
                self.mesh.deleteMe()
            except Exception:
                pass
            self._create(points)
            self.visible = True
            return
        if not self.visible:
            self.mesh.isVisible = True
            self.visible = True


class BearView:
    """熊。初めて行列が来た時に 1 回だけ作り、以後は transform と表示のみ更新する。"""

    def __init__(self, group: Any, H: float) -> None:
        """熊の状態を初期化する (メッシュは初回に作る)。"""
        self.group, self.H = group, H
        self.mesh = None
        self.visible = False

    def apply(self, m: M16 | None) -> None:
        """行列があれば表示して配置、None なら非表示にする。"""
        if m is None:
            if self.mesh is not None and self.visible:
                try:
                    self.mesh.isVisible = False
                except Exception:
                    pass
                self.visible = False
            return
        if self.mesh is None:
            self.mesh = add_part(self.group, *bear(self.H), effect(COLORS["bear"]))
            self.visible = True
        elif not self.visible:
            self.mesh.isVisible = True
            self.visible = True
        apply_m(self.mesh, m)


class FlowerView:
    """花 (茎・花びら・中心の 3 メッシュ)。初めて行列が来た時に作る。None は何もしない。"""

    def __init__(self, group: Any, H: float) -> None:
        """花の状態を初期化する (メッシュは初回に作る)。"""
        self.group, self.H = group, H
        self.meshes: list = []

    def apply(self, m: M16 | None) -> None:
        """行列があれば全パーツへ適用する。"""
        if m is None:
            return
        if not self.meshes:
            self.meshes = [
                add_part(self.group, c, n, i, effect(COLORS[key]))
                for key, c, n, i in flower(self.H)
            ]
        for mesh in self.meshes:
            apply_m(mesh, m)


def title_origin(center: Vec, w: float, h: float, eye: Vec, target: Vec) -> Vec | None:
    """画面に平行なテキストの中心を center に置くときの左上の位置。視線が鉛直なら None。"""
    d = v_norm(v_sub(target, eye))
    r = v_norm(v_cross(d, UP))
    if r == ZERO:
        return None
    u = v_cross(r, d)
    return v_add(center, v_add(v_scale(r, -0.5 * w), v_scale(u, 0.5 * h)))


def _title_font() -> str:
    """実行 OS に合う登頂記念テキストのフォント名 (Mac は title_font_mac)。"""
    return tr("title_font_mac" if sys.platform == "darwin" else "title_font")


class TitleView:
    """登頂記念テキスト (CustomGraphicsText、画面向きのビルボード)。

    API に中央揃えが無いので、カメラの向きから左上の位置を求めて中心を合わせる。
    カメラの指示が無いフレームは直前のずれ (無ければ 0 = 左上を中心に置く) を使う。
    作成に失敗したら以後は何もしない。
    """

    def __init__(self, group: Any, H: float) -> None:
        """テキスト・表示状態・ずれを初期化する。"""
        self.group, self.H = group, H
        self.text = ""
        self.ent = None
        self.visible = False
        self.failed = False
        self.offset: Vec = (0.0, 0.0, 0.0)

    def _create(self) -> None:
        """テキストエンティティを作成してビルボード化する。"""
        size = TITLE_SIZE_H * self.H
        try:
            self.ent = self.group.addText(
                self.text, _title_font(), size, core.Matrix3D.create()
            )
        except Exception:
            # フォントが無い環境では Arial で 1 回だけ再試行する
            self.ent = self.group.addText(
                self.text, "Arial", size, core.Matrix3D.create()
            )
        self.visible = True
        self.ent.color = fusion.CustomGraphicsSolidColorEffect.create(
            core.Color.create(*COLORS["title"], 255)
        )
        self.ent.billBoarding = fusion.CustomGraphicsBillBoard.create(None)

    def _size(self) -> tuple[float, float]:
        """テキストの幅・高さ。取れなければ文字数から見積もる。"""
        size = TITLE_SIZE_H * self.H
        try:
            w, h = float(self.ent.width), float(self.ent.height)
        except Exception:
            w = h = 0.0
        if w <= 0.0:
            w = len(self.text) * size
        if h <= 0.0:
            h = size
        return w, h

    def apply(self, center: Vec | None, camera: CameraFrame | None = None) -> None:
        """center があれば表示して配置、None なら非表示にする。"""
        if self.failed or not self.text:
            return
        if center is None:
            if self.ent is not None and self.visible:
                try:
                    self.ent.isVisible = False
                except Exception:
                    pass
                self.visible = False
            return
        try:
            if self.ent is None:
                self._create()
            elif not self.visible:
                self.ent.isVisible = True
                self.visible = True
            if camera is not None:
                w, h = self._size()
                o = title_origin(center, w, h, camera.eye, camera.target)
                if o is not None:
                    self.offset = v_sub(o, center)
            apply_m(self.ent, m_trans(v_add(center, self.offset)))
        except Exception:  # 中途半端な表示を残さないよう消す
            self.failed = True
            if self.ent is not None:
                try:
                    self.ent.deleteMe()
                except Exception:
                    pass
                self.ent = None


class Scene:
    """FrameOutput をグラフィックスへ反映する。"""

    def __init__(self, group: Any, H: float, settings: Settings) -> None:
        """全ビューを作成する (旗は必要になった時に作る)。"""
        self.group, self.H, self.settings = group, H, settings
        self.climber = ClimberView(group, H)
        self.rope = RopeView(group, H)
        self.flag: FlagView | None = None
        self.cup = CupView(group, H)
        self.snow = SnowView(group, H)
        self.bear = BearView(group, H)
        self.flower = FlowerView(group, H)
        self.title = TitleView(group, H)

    def set_title(self, text: str) -> None:
        """登頂記念テキストの文字列を設定する (表示は FrameOutput.title が来てから)。"""
        self.title.text = text

    @property
    def rope_fallbacks(self) -> int:
        """ロープを作り直した回数を返す。"""
        return self.rope.fallbacks

    @property
    def cloth_refits(self) -> int:
        """旗の布を作り直した回数を返す。"""
        return self.flag.fallbacks if self.flag else 0

    def apply(self, out: FrameOutput) -> None:
        """1 フレーム分の出力を反映する。"""
        self.climber.set_parts(out.parts)
        # rope_keep が真なら (将来の「ロープ維持」指示) ロープは更新しない
        if not getattr(out, "rope_keep", False):
            if out.rope is None:
                if self.rope.line is not None or self.rope.piton is not None:
                    self.rope.clear()
            else:
                try:
                    self.rope.apply(out.rope)
                except Exception:
                    self.rope.fallbacks += 1
        if out.flag is not None:
            if self.flag is None:
                self.flag = FlagView(self.group, self.H)
            self.flag.apply(out.flag)
        self.cup.apply(getattr(out, "cup", None))
        self.snow.apply(getattr(out, "snow", None))
        self.bear.apply(getattr(out, "bear", None))
        self.flower.apply(getattr(out, "flower", None))
        self.title.apply(getattr(out, "title", None), out.camera)

    def clear(self) -> None:
        """ロープを消す (グループ自体の削除は呼び出し側)。"""
        self.rope.clear()
