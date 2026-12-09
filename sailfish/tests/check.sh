#!/bin/sh
# check.sh: every file of src/ compiled for this machine with strict warnings, then through
# GCC's static analyzer (-fanalyzer: leaks, use after free, null dereferences, overflows).
# Needs a Qt 6 prefix with QtWebEngine (aqt install-qt linux desktop 6.8.3 linux_gcc_64
#   -m qtwebengine qtwebchannel qtpositioning -O ~/Qt), else the system's
#   (/usr/include/qt6); tests/stubs-keel/ stands in for Keel.
# Fails on any warning; Qt 6.8's deprecations are counted, not failed.
#   check.sh           warnings, then the analyzer
#   check.sh warnings  warnings only (fast)
set -e
cd "$(dirname "$0")/.."
[ -n "$QT" ] || QT=$(ls -d "$HOME"/Qt/6.*/gcc_64 2>/dev/null | sort -V | tail -n1)
I=$QT/include
[ -n "$QT" ] || I=/usr/include/qt6 # else the system's Qt 6 (Arch: qt6-webengine)
[ -d "$I/QtWebEngineCore" ] || { echo "no Qt 6 with QtWebEngine: set QT (see check.sh)" >&2; exit 1; }
B=tests/.build/check
mkdir -p $B

inc="-Itests/stubs-keel -Isrc -isystem $I"
for d in src/*/ src/*/*/; do inc="$inc -I$d"; done
for m in "$I"/Qt*; do inc="$inc -isystem $m"; done
echo '-std=c++17 -fPIC -DFUYO_VERSION=\"check\" -c -o /dev/null' "$inc" > $B/flags
warn="-O2 -Wall -Wextra -Wformat=2 -Wformat-truncation=2 -Wnull-dereference -Wduplicated-cond -Wduplicated-branches \
      -Wlogical-op -Wcast-align -Wimplicit-fallthrough -D_FORTIFY_SOURCE=2 -D_GLIBCXX_ASSERTIONS"

run() { # $1 log, then the flags; every file in parallel
    log=$1; shift
    # shellcheck disable=SC2086 # one word per flag
    ls src/*.cpp src/*/*.cpp src/*/*/*.cpp | xargs -P "$(nproc)" -n 1 ${CXX:-g++} @$B/flags $* > "$log" 2>&1 || true
}

run $B/warnings.log "$warn"
deprecated=$(grep -c 'Wdeprecated-declarations' $B/warnings.log || true)
others=$(grep 'warning:\|error:' $B/warnings.log | grep -vc 'Wdeprecated-declarations' || true)
echo "warnings: $others (+ $deprecated Qt deprecations), $B/warnings.log"
grep 'warning:\|error:' $B/warnings.log | grep -v 'Wdeprecated-declarations' || true

found=0
if [ "$1" != warnings ]; then
    run $B/analyzer.log "-O1 -w -fanalyzer"
    found=$(grep -c 'warning:\|error:' $B/analyzer.log || true)
    echo "analyzer: $found, $B/analyzer.log"
    grep 'warning:\|error:' $B/analyzer.log || true
fi
[ "$others" -eq 0 ] && [ "$found" -eq 0 ]
