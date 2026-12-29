#!/bin/sh
# app.sh: the real Fuyō built for this machine and used as a hand would, on mock sites
# (app/net.py, app/www/) under Xvfb, its own data and D-Bus session: app/test_*.py, each class in a
# namespace without a network (app/ns.sh). No phone; a request to any real site fails the test.
# Env: KEEL_QML, as qml.sh (its build folder also gives libkeel-sailfishapp); without it nothing
# runs. KEEL_THEME_ICON_DIRS: the phone's icons, for true pictures (SHOTS=folder keeps them).
# JOBS: how many classes at once; SLOW=3: waits three times as long, on a busy PC.
#   app.sh                       every test
#   app.sh Tabs Find             two classes
#   app.sh Tabs.test_restored    one test
set -e
cd "$(dirname "$0")/.."
[ -n "$KEEL_QML" ] || { echo "app tests: not run, set KEEL_QML to a host Keel build's qml/"; exit 0; }
for t in Xvfb dbus-run-session unshare setpriv openssl certutil; do
    command -v $t > /dev/null || { echo "app tests: not run, no $t" >&2; exit 1; }
done
K=$(cd "$KEEL_QML/.." && pwd)
B=$PWD/tests/.build/app
mkdir -p "$B"
include=$(sed -n 's/^CMAKE_HOME_DIRECTORY:INTERNAL=//p' "$K/CMakeCache.txt")/sailfishapp/include
I=/usr/include/qt6
[ -d $I/QtWebEngineCore ] || { echo "app tests: no $I/QtWebEngineCore (qt6-webengine)" >&2; exit 1; }
inc="-I$include -Isrc -I$I"
for d in src/*/ src/*/*/; do inc="$inc -I$d"; done
for m in "$I"/Qt*; do inc="$inc -I$m"; done
private=$(ls -d $I/QtGui/6.* | tail -n1) # the driver's touches and keyboard: QWindowSystemInterface, QPlatformInputContext
core=$I/QtCore/${private##*/}
echo "-std=c++17 -O1 -w -fPIC -DFUYO_VERSION=\\\"test\\\" $inc -I$private -I$private/QtGui -I$core -I$core/QtCore" > "$B/flags.new"
cmp -s "$B/flags.new" "$B/flags" || { rm -f "$B"/*.o; mv "$B/flags.new" "$B/flags"; }
for h in $(grep -l Q_OBJECT src/*.h src/*/*.h src/*/*/*.h); do
    m=$B/moc_$(basename "$h" .h).cpp
    [ "$m" -nt "$h" ] || /usr/lib/qt6/moc -Isrc "$h" -o "$m"
done
# Each file again when it, or a header it reads (-MMD's .d), changed.
for c in src/*.cpp src/*/*.cpp src/*/*/*.cpp "$B"/moc_*.cpp tests/app/driver.cpp; do
    o=$B/$(echo "${c#"$B"/}" | tr / _).o
    # shellcheck disable=SC2046 # one word per file
    [ -e "$o" ] && [ -z "$(find $(sed -e 's/^[^:]*://' -e 's/\\$//' "$o.d") -newer "$o" 2>&1)" ] || echo "$c $o"
done | xargs -r -P "$(nproc)" -n 2 sh -c '${CXX:-g++} @"$0" -MMD -MF "$2.d" -c "$1" -o "$2"' "$B/flags"
g++ "$B"/*.o -o "$B/fuyo" -L"$K/sailfishapp" -lkeel-sailfishapp -Wl,-rpath,"$K/sailfishapp" -lQt6WebEngineQuick -lQt6WebEngineCore \
    -lQt6WebChannelQuick -lQt6WebChannel -lQt6Quick -lQt6Qml -lQt6Gui -lQt6DBus -lQt6Sql -lQt6Network -lQt6Concurrent -lQt6Core
[ "$B/mocks" -nt tests/app/mocks.cpp ] || ${CXX:-g++} @"$B/flags" tests/app/mocks.cpp -o "$B/mocks" -lQt6DBus -lQt6Core
echo "== the app, on mock sites"
FUYO_BIN=$B/fuyo FUYO_MOCKS=$B/mocks KEEL_QML=$K/qml exec python3 -B tests/app/run.py "$@"
