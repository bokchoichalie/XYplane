#!/bin/bash
# Runs a Python script inside XYplane with no window. The script sees `xy`, the open project.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
home="${XYPLANE_SKILL_HOME:-$HOME/.xyplane-skill}"
script="$1"
shift
# A sandbox can lack Arial and Korean letters, so the skill brings its own fonts.
export FONTCONFIG_FILE="$here/fonts/fonts.conf"
export PYTHONPATH="$here/app${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
# The skill leaves out the icons of the window, and Qt would warn about each one.
export QT_LOGGING_RULES="qt.svg.warning=false"
exec "$home/venv/bin/python" -m xyplane --background --python "$script" -- "$@"
