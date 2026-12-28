#!/bin/bash
# Prepares XYplane in a Linux sandbox. It is safe to run again: finished steps are skipped.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
home="${XYPLANE_SKILL_HOME:-$HOME/.xyplane-skill}"
python="$home/venv/bin/python"

# The virtual environment keeps the packages of the sandbox itself unchanged and reuses the ones that fit.
if [ ! -x "$python" ]; then
    mkdir -p "$home"
    python3 -m venv --system-site-packages "$home/venv" >/dev/null 2>&1 \
        || python3 -m venv --system-site-packages --without-pip --clear "$home/venv"
fi
if "$python" -m pip --version >/dev/null 2>&1; then
    pip=("$python" -m pip)
else
    pip=(python3 -m pip --python "$python")
fi
"${pip[@]}" install --quiet --disable-pip-version-check -r "$here/scripts/requirements.txt"

loads() {
    QT_QPA_PLATFORM=offscreen "$python" -c "from PySide6 import QtSvg, QtWidgets; QtWidgets.QApplication([])" 2>&1
}

if ! loads >/dev/null; then
    as_root=()
    [ "$(id -u)" = 0 ] || as_root=(sudo -n)
    # A failure here is not final: the check below decides.
    {
        "${as_root[@]}" apt-get update -qq
        "${as_root[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
            libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0
    } >"$home/apt.log" 2>&1 || echo "note: system packages were not installed; see $home/apt.log"
fi

if ! problem="$(loads)"; then
    echo "XYplane cannot start here: $problem" >&2
    exit 1
fi
echo "XYplane is ready. Run a script with: bash $here/scripts/xy.sh job.py"
