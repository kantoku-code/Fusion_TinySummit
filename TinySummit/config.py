# Fusion360API Python module
"""TinySummit の定数と設定値を定義する。"""

from __future__ import annotations

import math
from dataclasses import dataclass

DEBUG = False  # True で統計・FPS をサマリーに追記し、start/summit マーカーを表示
UP = (0.0, 0.0, 1.0)
DURATION = (
    30.0  # 移動 (歩行 + ロープ登攀) の標準時間の上限 (s)。固定動作の時間は別に上乗せ
)
WALK_SPEED_H = 1.0  # 普段の歩行速度 (H/s)。標準時間が DURATION を超えるときだけ速める
T_READY = 0.8
SIZE_RATIO = 0.04  # H = diag * SIZE_RATIO
EDGE_RATIO = 1.0 / 40.0  # maxSideLength = diag * EDGE_RATIO
MAX_TRIS = 60_000
SEARCH_TIMEOUT = 8.0
PLAN_TIMEOUT_S = 20.0  # 経路探索 (plan 段階) 全体の上限時間 (s)。超えたら手を振る演出にする
W_SLOPE = 1.5
W_DOWN = 3.0
W_PROHIBIT = 30.0
ROPE_ENABLED = True
ROPE_ENTER_DEG = 65.0  # 斜面角 (acos(n.UP)) がこれ以上でロープ区間へ
ROPE_EXIT_DEG = 55.0  # これ未満で離脱 (ヒステリシス)
ROPE_MIN_LEN_H = 0.8  # これより短い区間はロープを使わない (H 単位)
ROPE_MERGE_GAP_H = 1.0  # これより近い区間は結合
ROPE_SPEED = 0.5  # 歩行に対するロープ登攀の速度比
T_ROPE_SETUP = 1.0  # ロープを取り出して投げ、壁へ向く
T_ROPE_STOW = 0.6  # ロープを回収して歩行姿勢へ戻る
W_OVERHANG = 4.0  # ROPE_ENABLED 時の A* オーバーハング罰 (W_PROHIBIT の代わり)
W_AIR = 1.0  # 空中リンク (ボディ間) のコスト倍率。1.0 で距離そのもの (最短距離)
AIR_MIN_GAP_H = 0.5  # これ未満の空中リンクはロープを使わず歩いてまたぐ (H 単位)
AIR_SAG_RATIO = 0.08  # 空中ロープのたるみ = スパン長 * この比
AIR_HANG_H = 0.9  # 空中でロープにぶら下がるときの、ロープから足元までの高さ (H 単位)
COS_PROHIBIT = math.cos(math.radians(100.0))
FPS = 30
GROUP_ID = "TinySummit.v1"
SHOW_TRAIL = False
HIDE_OTHER_BODIES = True  # 実行中は他のボディを非表示にし、終了時に戻す
FOLLOW_CAMERA = True  # 登山者の側面を追うカメラ (終了時に元へ戻す)
ORBIT_SEC = 6.0  # 登頂後にカメラが 1 周する時間
CAM_DIST_H = 7.0  # カメラ距離 (登山者の身長 H 単位)
CAM_CHECK_S = 0.15  # 登山者がカメラから見えるかを判定する間隔 (s)
CAM_RETURN_S = 1.0  # 回避中、既定位置がこの時間見え続けたら戻す (s)
CAM_MIN_DIST_H = 2.0  # 遮蔽で寄るときの最短カメラ距離 (H 単位)
COLORS = {
    "trail": (255, 140, 0),
    "start": (40, 200, 70),
    "summit": (255, 220, 0),
    "blue": (40, 90, 200),
    "boot": (80, 50, 30),
    "orange": (255, 130, 20),
    "skin": (240, 190, 150),
    "helmet": (250, 210, 30),
    "black": (20, 20, 20),
    "brown": (120, 80, 45),
    "flag": (255, 120, 0),
    "pole": (225, 225, 225),
    "rope": (139, 90, 43),
    "piton": (170, 170, 170),
    "mug": (245, 245, 240),
    "bear": (90, 60, 35),
    "snow": (250, 250, 255),
    "stem": (60, 150, 60),
    "petal": (240, 110, 170),
    "flower_center": (255, 210, 40),
    "title": (210, 40, 40),
}
TITLE_SIZE_H = 0.4  # 登頂記念テキストの文字サイズ (H 単位)
TITLE_HEIGHT_H = 2.0  # 登頂記念テキストの中心の高さ (足元から、H 単位)

# --- 以下は a1 のリテラルを定数化したもの ---
T_ARRIVAL = 0.5  # a1 L1526 animate_summit: t_arr
T_PLANT = 1.0  # a1 L1526 animate_summit: t_plant
T_CELEBRATE = 2.0  # a1 L1526 animate_summit: t_cel
T_SPAWN = 0.5  # 登山家が現れる時間
T_FLAG_DRAW = 1.0  # リュックから旗を取り出す時間
T_IDLE = 3.0  # 万歳後に旗の横で待機する時間
T_REST = 2.0  # ロープ登攀後の一休み (疲れている)
T_COFFEE = 3.0  # コーヒー休憩
T_WAVE = 2.5  # 経路が無いときに手を振る時間
EVENT_PROB = 0.3  # 各イベント (雪・熊・花) を独立に起こす確率
T_SNOW = 5.0  # 雪が降る時間 (歩行中またはロープ登攀中)
SNOW_SPEED = 0.5  # 雪の間の移動速度比 (歩行・ロープ登攀とも)
SNOW_COUNT = 70  # 雪片の数
T_BEAR_SURPRISE = 0.8  # 熊に驚く時間
T_BEAR_FLEE = 2.0  # 熊から逃げる時間
BEAR_FLEE_SPEED = 1.5  # 熊から逃げるときの歩行速度比 (戻りは等倍で同じ距離を歩く)
T_FLOWER = 3.5  # 花を愛でる時間
EVENT_GAP_H = 2.0  # イベント同士の最小間隔 (H 単位)
HIKE_DEG = 15.0  # これ以上の斜面角で HIKE
SCRAMBLE_DEG = 40.0  # これ以上の斜面角で SCRAMBLE
MOTION_HYST_DEG = 4.0  # 歩行モード切替のヒステリシス幅
STITCH_RATIO = 0.6  # a1 L1643: stitch_boundaries の半径 = 0.6 * mean_e (平均辺長比)
MESH_TOL_RATIO = 1e-5  # a1 L916: merge_mesh の tol = max(diag * 1e-5, 1e-7)
MESH_TOL_MIN = 1e-7  # a1 L916: 上記の下限 (絶対値)
PREPARE_BUDGET_S = 0.04  # 準備フェーズで 1 フレームに使う時間の上限
GRACE_S = 0.5  # 開始直後に中断判定を行わない猶予
MAX_START_TRIES = 3  # a1 L1650: 試行する start の最大数
FACE_YIELD_EVERY = 20  # メッシュ化でこの面数ごとに制御を返す


@dataclass(frozen=True)
class Settings:
    """実行ごとの設定値。将来のダイアログ入力に対応する。"""

    duration: float = DURATION
    size_ratio: float = SIZE_RATIO
    follow_camera: bool = FOLLOW_CAMERA
    show_trail: bool = SHOW_TRAIL
    hide_other_bodies: bool = HIDE_OTHER_BODIES
    debug: bool = DEBUG


DEFAULT_SETTINGS = Settings()
