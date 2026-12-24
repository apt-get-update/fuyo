#!/bin/sh
# qml.sh: the QML host tests (tests/qml/tst_*.qml) on a Keel built for this machine, no phone.
# Each runs twice: offscreen (the software scene graph), then on OpenGL under Xvfb (the GPU
# paths: FilteredImage over a live source), when xvfb-run is there.
# Env: KEEL_QML, the qml/ folder of a host Keel build (cmake -S keel -B $build; see
# ../../CLAUDE.md); without it nothing runs. QT_BIN: Qt 6's tools (default /usr/lib/qt6/bin).
#   qml.sh            every test
#   qml.sh glass      only tst_glass.qml
set -e
cd "$(dirname "$0")"
[ -n "$KEEL_QML" ] || { echo "qml tests: not run, set KEEL_QML to a host Keel build's qml/"; exit 0; }
runner=${QT_BIN:-/usr/lib/qt6/bin}/qmltestrunner
[ -x "$runner" ] || { echo "no $runner (set QT_BIN)" >&2; exit 1; }
export QT_LOGGING_RULES="qt.accessibility.atspi=false" # no session bus in Xvfb
input=qml
[ -z "$1" ] || input=qml/tst_$1.qml
rc=0
echo "== qml, offscreen"
QT_QPA_PLATFORM=offscreen "$runner" -import "$KEEL_QML" -input "$input" || rc=1
if command -v xvfb-run > /dev/null; then
    echo "== qml, OpenGL (Xvfb)"
    QT_QPA_PLATFORM=xcb xvfb-run -a "$runner" -import "$KEEL_QML" -input "$input" || rc=1
else
    echo "== qml, OpenGL: not run, no xvfb-run"
fi
exit $rc
