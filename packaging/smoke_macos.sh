#!/usr/bin/env bash
# Install the app from the built DMG into a temporary folder and run it: background mode, the MCP server, and the
# window opened with a project the way Finder does it. Leaves dist/smoke.png and dist/window.png to look at.
set -euo pipefail

cd "$(dirname "$0")/.."
work="$(mktemp -d)"
volume="$work/volume"
pid=""
cleanup() {
    [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
    hdiutil detach "$volume" -quiet 2>/dev/null || true
    rm -rf "$work"
}
trap cleanup EXIT

hdiutil attach dist/XYplane-*-macos-*.dmg -mountpoint "$volume" -nobrowse -quiet
ditto "$volume/XYplane.app" "$work/XYplane.app"
codesign --verify --deep --strict "$work/XYplane.app"
cli="$work/XYplane.app/Contents/MacOS/xyplane-cli"

cat > "$work/job.py" <<'EOF'
xy.add_book("Tensile", {"Strain": [0, 0.1, 0.2], "Stress": [0, 210, 320]}, units={"Stress": "MPa"})
xy.plot("Tensile", "Strain", "Stress", kind="scatter", name="Stress-strain")
EOF
"$cli" --background --python "$work/job.py" --save "$work/tensile.xyp" --export dist/smoke.png --overwrite
test -s "$work/tensile.xyp"
test -s dist/smoke.png
echo "Background mode works"

.venv/bin/python packaging/smoke_mcp.py "$cli"

open -a "$work/XYplane.app" "$work/tensile.xyp"
# The window makes the lock file when it has opened the project.
for _ in $(seq 60); do
    [ -e "$work/tensile.xyp.lock" ] && break
    sleep 1
done
pid="$(pgrep -f "$work/XYplane.app/Contents/MacOS/XYplane" | head -n 1 || true)"
test -n "$pid"
test -e "$work/tensile.xyp.lock"
sleep 5
screencapture -x dist/window.png || echo "No screen capture on this machine"
kill -0 "$pid"
if grep -l Traceback "$HOME"/.xyplane/logs/*.log 2>/dev/null; then
    cat "$HOME"/.xyplane/logs/*.log
    exit 1
fi
echo "The window opened the project"
