#!/bin/bash
# Keep this script in the installer folder next to the TinySummit folder.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SOURCE="$(cd "$SCRIPT_DIR/.." && pwd)/TinySummit"
ADDINS="$HOME/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns"
DESTINATION="$ADDINS/TinySummit"

finish() {
    echo
    read -r -p "Press Enter to close." _
    exit "$1"
}

if [ ! -f "$SOURCE/TinySummit.manifest" ]; then
    echo "ERROR: TinySummit folder was not found next to the installer folder."
    echo "Expected: \"$SOURCE\""
    finish 1
fi

echo "TinySummit will be copied to:"
echo "\"$DESTINATION\""
echo
read -r -p "Copy TinySummit to the Fusion add-ins folder? [y/N] " answer
case "$answer" in
    [Yy]*) ;;
    *)
        echo "Installation cancelled."
        finish 0
        ;;
esac

if ! mkdir -p "$DESTINATION" || ! cp -R "$SOURCE/." "$DESTINATION/"; then
    echo
    echo "ERROR: TinySummit installation failed. See the copy errors above."
    finish 1
fi

echo
echo "TinySummit installation completed. Restart Fusion if it is running."
open "$DESTINATION"
finish 0
