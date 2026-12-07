# Fusion360API Python module
"""ユーザーに見える文字列とその取得関数を定義する。"""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "ja": {
        "button_name": "TinySummit",
        "button_tooltip": "選択したボディを山に見立てて、小さな登山家が山頂を目指します。",
        "bodies_label": "山",
        "bodies_prompt": "山にするソリッドボディを選択 (複数可・最初に選んだボディのクリック位置から出発)",
        "ok_button": "登山開始",
        "message_title": "TinySummit",
        "open_design": "デザインを開いてください。",
        "panel_missing": "ツールバーパネルが見つかりません。",
        "mesh_failed": "このボディをメッシュ化できませんでした。",
        "no_route": "今回はここでひと休み。\n\nどんな冒険にも、それぞれの道があります。",
        "summary": (
            "登頂成功！\n{name}\nまたひとつ、小さな冒険を達成しました。\n\n"
            "標高: {elevation:.1f} mm\n登山距離: {distance:.1f} mm\n登山時間: {seconds:.1f} 秒\n\n"
            "すべてのモデルは山である。"
        ),
        "mountain": "{name} 山",
        "mountain_multi": "{name} 山 ほか {others} つ",
        "summit_title": "登頂成功！",
        "summary_debug": (
            "\n\n[DEBUG]\n頂点数: {n_verts}\n三角形数: {n_tris}\n"
            "辺長 最大 / 平均: {max_e:.2f} / {mean_e:.2f} mm\n"
            "経路頂点数: {n_pts} (元 {n_raw})\nA* 時間: {t_astar:.2f} 秒\n"
            "メッシュ時間: {t_mesh:.2f} 秒\nアセンブリ: {branch}\n"
            "縫合リンク数: {stitched}\n平均 FPS: {fps:.1f}\n旗の再フィット: {cloth_refits}\n"
            "ロープ区間数: {rope_sections}\nロープ長: {rope_length:.1f} mm\n"
            "ロープ線の再フィット: {rope_refits}\nイベント: {events}"
        ),
        "stopped_debug": "中断: {reason}",
        "failed": "エラーが発生しました:\n{details}",
        "frame_failed_log": "TinySummit frame error:\n{details}",
        "cleanup_failed_log": "TinySummit cleanup error:\n{details}",
    },
}

_language = "ja"


def set_language(code: str) -> None:
    """表示言語を切り替える。未対応の言語は無視する。"""
    global _language
    if code in MESSAGES:
        _language = code


def current_language() -> str:
    """現在の表示言語コードを返す。"""
    return _language


def tr(key: str, /, **values: object) -> str:
    """キーに対応する文字列を返す。値があれば書式化する。"""
    table = MESSAGES.get(_language, MESSAGES["ja"])
    template = table.get(key)
    if template is None:
        template = MESSAGES["ja"][key]
    return template.format(**values) if values else template
