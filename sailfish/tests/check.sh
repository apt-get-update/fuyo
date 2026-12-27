#!/bin/sh
# check.sh: every file of src/ compiled for this machine with strict warnings, then through
# GCC's static analyzer (-fanalyzer: leaks, use after free, null dereferences, overflows).
# Needs a Qt 6 prefix with QtWebEngine (aqt install-qt linux desktop 6.8.3 linux_gcc_64
#   -m qtwebengine qtwebchannel qtpositioning -O ~/Qt), else the system's
#   (/usr/include/qt6); tests/stubs-keel/ stands in for Keel.
# Fails on any warning; Qt 6.8's deprecations are counted, not failed. Then qml/ through
# qmllint (QT_BIN: its folder; default $QT/bin, else /usr/lib/qt6/bin), no warning either.
#   check.sh           warnings, then the analyzer, then qmllint
#   check.sh warnings  warnings and qmllint only (fast)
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

# qml/ through qmllint, with no warning. Off: what it cannot know here, Sailfish's modules
# (Silica is not on this machine) and the store/adblock context properties (unqualified);
# a line that means it says so with a // qmllint disable <category> (as Ryūgin's run.sh).
if [ -z "$QT_BIN" ]; then
    QT_BIN=/usr/lib/qt6/bin
    [ -n "$QT" ] && QT_BIN=$QT/bin
fi
qml=1
if [ -x "$QT_BIN/qmllint" ]; then
    # shellcheck disable=SC2046 # one word per file
    "$QT_BIN/qmllint" -I qml -W 0 --import disable --unqualified disable --unresolved-type disable \
        --missing-property disable --unresolved-alias disable --incompatible-type disable \
        $(find qml -name '*.qml' | sort) > $B/qmllint.log 2>&1 && qml=0
    echo "qmllint: $(grep -c '^Warning' $B/qmllint.log), $B/qmllint.log"
    [ "$qml" -eq 0 ] || cat $B/qmllint.log
else
    echo "qmllint: not run, no $QT_BIN/qmllint (set QT_BIN)"
fi
# Names the phone's Qt 6.8 refuses and a newer qmllint lets through: the file does not load there.
old='(abstract|boolean|byte|char|double|final|float|goto|int|long|native|short|synchronized|throws|transient|volatile)'
if grep -rnE --include='*.qml' --include='*.js' "function[^(]*\\(([^):]*, *)?$old *[,):]|(var|let|const) +$old\\b|\\b$old *=>" qml; then
    echo "qml: a word reserved on the phone's Qt 6.8 used as a name (above)"
    qml=1
fi
# The README's badge: clean, or the findings counted (red).
n=$((others + found + $(grep -c '^Warning' $B/qmllint.log 2>/dev/null || true)))
if [ "$n" -eq 0 ] && [ "$qml" -eq 0 ]; then
    tests/badge.sh lint clean > ../docs/lint.svg
else
    if [ "$n" -gt 0 ]; then v="$n issues"; else v=failed; fi
    tests/badge.sh lint "$v" fail > ../docs/lint.svg
    exit 1
fi
