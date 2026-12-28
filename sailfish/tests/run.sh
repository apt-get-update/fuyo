#!/bin/sh
# run.sh: Fuyō's C++ tests, built for this machine (not the phone) with its own Qt 6, then run.
# Only the code without a screen: AdBlock, bookmarks' HTML import/export, file name helpers,
# the schemes opened from outside.
# QtWebEngine is not needed: tests/stubs/ stands in for the bit the AdBlock core reads.
#   run.sh             build and run every test, with AddressSanitizer and UBSan
#   run.sh adblock     only tst_adblock
#   run.sh bench       the AdBlock benchmark, built -O2 without sanitizers
# Env: QT, a Qt 6 prefix (include/, lib/, libexec/moc); else the newest ~/Qt/6.*/gcc_64
# (aqt install-qt linux desktop 6.8.3 linux_gcc_64 -O ~/Qt); else Qt 6 from pkg-config.
# FUZZ_ITERATIONS: tst_fuzz's inputs per target (default 20000).
set -e
cd "$(dirname "$0")"
S=../src B=.build
[ -n "$QT" ] || QT=$(ls -d "$HOME"/Qt/6.*/gcc_64 2>/dev/null | sort -V | tail -n1)

modules="Core Gui Network Qml Sql Test"
if [ -n "$QT" ]; then
    qt="-I$QT/include" libs="-L$QT/lib -Wl,-rpath,$QT/lib"
    for m in $modules; do qt="$qt -I$QT/include/Qt$m" libs="$libs -lQt6$m"; done
    MOC=$QT/libexec/moc
else
    pc=$(for m in $modules; do printf 'Qt6%s ' $m; done)
    # shellcheck disable=SC2086 # one word per module
    pkg-config --exists $pc || { echo "no Qt 6: install qt6-base-dev qt6-declarative-dev, or set QT to a Qt 6 prefix" >&2; exit 1; }
    # shellcheck disable=SC2086
    qt=$(pkg-config --cflags $pc) libs=$(pkg-config --libs $pc)
    MOC=$(pkg-config --variable=libexecdir Qt6Core)/moc
    [ -x "$MOC" ] || MOC=/usr/lib/qt6/libexec/moc
fi
[ -x "$MOC" ] || { echo "moc not found: $MOC" >&2; exit 1; }

inc="-Istubs -I$B -I$S"
for d in $S/*/ $S/*/*/; do inc="$inc -I$d"; done
warn="-Wall -Wextra -Wformat=2 -Wnull-dereference -Wduplicated-cond -Wlogical-op"

# test name, then the sources it needs; headers with Q_OBJECT get moc'ed.
adblock="adblock/adblockrule.cpp adblock/adblockmatcher.cpp adblock/adblocksearchtree.cpp adblock/adblocknetworkrequest.cpp adblock/adblockscripts.cpp tools/qztools.cpp"
bookmarks="bookmarks/bookmarkitem.cpp bookmarks/bookmarksexport/bookmarksexporter.cpp bookmarks/bookmarksexport/htmlexporter.cpp bookmarks/bookmarksimport/bookmarksimporter.cpp bookmarks/bookmarksimport/htmlimporter.cpp"
if [ "$1" = bench ]; then
    CXX="${CXX:-g++} -std=c++17 -O2 -DNDEBUG -fPIC $warn"
    tests="bench $adblock"
else
    CXX="${CXX:-g++} -std=c++17 -g -O1 -fPIC $warn -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer"
    tests="
adblock $adblock
bookmarkshtml $bookmarks
qztools tools/qztools.cpp
links links.cpp
greasemonkey greasemonkey/gm_manager.cpp greasemonkey/gm_script.cpp greasemonkey/gm_downloader.cpp greasemonkey/gm_jsobject.cpp tools/delayedfilewatcher.cpp tools/qztools.cpp
sites fetched.cpp tools/scripts.cpp tools/qztools.cpp tools/sqldatabase.cpp autofill/autofill.cpp autofill/passwordmanager.cpp autofill/passwordbackends/databasepasswordbackend.cpp autofill/passwordbackends/passwordbackend.cpp opensearch/opensearchreader.cpp opensearch/opensearchengine.cpp opensearch/opensearchenginedelegate.cpp
fuzz $adblock $bookmarks
"
fi

mkdir -p $B
rm -f $B/failed
echo "$tests" | while read -r name srcs; do
    [ -n "$name" ] || continue
    [ -z "$1" ] || [ "$1" = "$name" ] || continue
    objs=
    for c in $srcs; do
        h=$S/${c%.cpp}.h
        if grep -q Q_OBJECT "$h" 2>/dev/null; then
            "$MOC" $inc "$h" -o "$B/moc_$(basename "${c%.cpp}").cpp"
            objs="$objs $B/moc_$(basename "${c%.cpp}").cpp"
        fi
        objs="$objs $S/$c"
    done
    "$MOC" $inc "tst_$name.cpp" -o "$B/tst_$name.moc"
    # shellcheck disable=SC2086 # one word per flag and file
    $CXX $inc $qt "tst_$name.cpp" $objs $libs -o "$B/tst_$name"
    echo "== tst_$name"
    # OPENSSL_MODULES: Falkon names a script's storage with MD4; Qt loads OpenSSL's legacy module
    # for it, which leaks at exit (OpenSSL 4.1, a program with nothing but that call too).
    OPENSSL_MODULES=/nonexistent QT_QPA_PLATFORM=offscreen "$B/tst_$name" -o "$B/tst_$name.txt,txt" -o -,txt || echo "$name" >> "$B/failed"
done

if [ -s "$B/failed" ]; then
    echo "FAILED: $(tr '\n' ' ' < "$B/failed")" >&2
    if [ -z "$1" ]; then # the README's badge turns red: failed functions, else failed programs
        n=$(cat $B/tst_*.txt | sed -n 's/^Totals: [0-9]* passed, \([0-9]*\) failed.*/\1/p' | awk '{ s += $1 } END { print s + 0 }')
        [ "$n" -gt 0 ] || n=$(wc -l < "$B/failed")
        ./badge.sh tests "$n failed" fail > ../../docs/tests.svg
    fi
    rm "$B/failed"
    exit 1
fi
echo "all passed"
# The whole run passed: the README's badge counts its tests.
if [ -z "$1" ]; then
    n=$(cat $B/tst_*.txt | sed -n 's/^Totals: \([0-9]*\) passed.*/\1/p' | awk '{ s += $1 } END { print s }')
    ./badge.sh tests "$n pass" > ../../docs/tests.svg
fi
