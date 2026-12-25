#!/usr/bin/env bash
# Build dist/XYplane.app and dist/XYplane-<version>-macos-<arch>.dmg. Run on macOS, from any folder.
set -euo pipefail

cd "$(dirname "$0")/.."
python=".venv/bin/python"
app="dist/XYplane.app"
arch="$(uname -m)"
version="$("$python" -c 'import xyplane; print(xyplane.__version__)')"

rm -rf build dist
PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR=1 \
    "$python" -m PyInstaller --noconfirm --workpath build --distpath dist packaging/xyplane.spec

# The license files go inside the app, so they stay with it after the user drags it out of the disk image.
"$python" tools/third_party_notices.py
cp LICENSE "$app/Contents/Resources/LICENSE.txt"
cp THIRD_PARTY_NOTICES.txt "$app/Contents/Resources/THIRD_PARTY_NOTICES.txt"

# New files break the seal that PyInstaller made. "-" is an ad-hoc signature: Apple Silicon runs no unsigned code,
# and without a Developer ID certificate macOS still asks the user to allow the app once.
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"

# A wheel built for a newer macOS would crash at import on the oldest version the app claims to support.
# The PySide6 binding files are left out: they carry the version of the machine that built them, not the one they
# need. smoke_macos.sh loads them on the oldest supported version instead.
minimum="$(/usr/libexec/PlistBuddy -c 'Print :LSMinimumSystemVersion' "$app/Contents/Info.plist")"
versions="$(find "$app" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0 \
    | xargs -0 -n 50 otool -l 2>/dev/null \
    | awk '/^[^ ].*:$/ { file = $0 } $1 == "minos" { print $2, file }' \
    | grep -vE '/(PySide6|shiboken6)/[^/]*\.abi3\.' | sort -uV || true)"
needed="$(printf '%s\n' "$versions" | tail -n 1 | cut -d ' ' -f 1)"
echo "Needs macOS $needed, claims $minimum"
if [ -z "$needed" ] || [ "$(printf '%s\n' "$needed" "$minimum" | sort -V | tail -n 1)" != "$minimum" ]; then
    echo "A bundled library needs a newer macOS than LSMinimumSystemVersion:" >&2
    printf '%s\n' "$versions" | grep "^$needed " >&2 || true
    exit 1
fi

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
ditto "$app" "$stage/XYplane.app"
ln -s /Applications "$stage/Applications"
cp LICENSE "$stage/LICENSE.txt"
cp THIRD_PARTY_NOTICES.txt "$stage/THIRD_PARTY_NOTICES.txt"

dmg="XYplane-$version-macos-$arch.dmg"
hdiutil create -volname "XYplane $version" -srcfolder "$stage" -ov -format UDZO "dist/$dmg"
(cd dist && shasum -a 256 "$dmg" > SHA256SUMS-macos.txt)
echo "Built dist/$dmg"
