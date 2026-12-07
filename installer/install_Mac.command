#!/bin/bash
# Keep this script in the installer folder next to the TinySummit folder.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SOURCE="$(cd "$SCRIPT_DIR/.." && pwd)/TinySummit"
ADDINS="$HOME/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns"
DESTINATION="$ADDINS/TinySummit"

finish() {
    echo
    read -r -p "Press Enter to close. / Enter キーで閉じます。" _
    exit "$1"
}

if [ ! -f "$SOURCE/TinySummit.manifest" ]; then
    echo "ERROR: TinySummit folder was not found next to the installer folder."
    echo "エラー: installer フォルダーの隣に TinySummit フォルダーが見つかりません。"
    echo "Expected / 想定パス: \"$SOURCE\""
    finish 1
fi

echo "TinySummit will be copied to:"
echo "TinySummit のコピー先:"
echo "\"$DESTINATION\""
echo
read -r -p "Copy TinySummit to the Fusion add-ins folder? / Fusion のアドインフォルダーに TinySummit をコピーしますか？ [y/N] " answer
case "$answer" in
    [Yy]*) ;;
    *)
        echo "Installation cancelled."
        echo "インストールを中止しました。"
        finish 0
        ;;
esac

if ! mkdir -p "$DESTINATION" || ! cp -R "$SOURCE/." "$DESTINATION/"; then
    echo
    echo "ERROR: TinySummit installation failed. See the copy errors above."
    echo "エラー: TinySummit のインストールに失敗しました。上のコピーエラーを確認してください。"
    finish 1
fi

echo
echo "TinySummit installation completed. Restart Fusion if it is running."
echo "TinySummit のインストールが完了しました。Fusion が起動中の場合は再起動してください。"
open "$DESTINATION"
finish 0
