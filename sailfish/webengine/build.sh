#!/bin/sh
# webengine/build.sh STEP...: Fuyō's own web engine, QtWebEngine 6.140 (Chromium 140) on the phone's
# Qt 6.8, with RooTitanium's droidmedia video decoder (hardware H.264, H.265, VP9), the phone's
# cameras and GPU driver, cross-built for the phone (aarch64) with clang.
# It enters the Nix shell next to it by itself (shell.nix: the host tools, pinned).
#   sysroot    the phone's headers and libraries, from Jolla's and Chum's RPMs  ($WORK/sysroot)
#   fetch      Qt's source, RooTitanium's patches and decoder, ours             ($WORK/src)
#   configure  cmake                                                            ($WORK/build)
#   build      the engine, its process, its QML modules: hours the first time, minutes after a
#              change. All errors in one run; jobs that ran out of memory are tried again, fewer
#              at a time. Logs in $WORK/logs. Exits 1 if anything is missing.
#   stage      what the package ships, stripped ($WORK/stage/usr/lib64/fuyo), and the headers to
#              compile Fuyō with ($WORK/stage-devel/usr/include/qt6)
#   all        the five in a row
#   closure H  after a build on host H (same $WORK path there): copy the Nix shell's tools back
#              from it, so they are not built again here (the Qt host tools: about 1 h)
# Env: WORK (default sailfish/webengine/.work, about 60 GB), JOBS (default: all threads).
set -e
cd "$(dirname "$0")"
HERE=$PWD WORK=${WORK:-$PWD/.work} JOBS=${JOBS:-$(nproc)}
if [ -z "$TARGET_CLANG" ]; then
    mkdir -p "$WORK"
    if [ "$1" = closure ]; then
        [ -n "$2" ] || { echo "usage: build.sh closure HOST" >&2; exit 1; }
        p=$(ssh "$2" readlink "$WORK/shell-root")
        nix-copy-closure --from "$2" "$p"
        nix-store --add-root "$WORK/shell-root" -r "$p" >/dev/null
        echo "closure: $p"; exit
    fi
    # $WORK/shell-root keeps the shell's tools safe from nix-collect-garbage.
    nix-build shell.nix -A inputDerivation -o "$WORK/shell-root" >/dev/null
    exec nix-shell shell.nix --run "./build.sh $*"
fi
V=6.140.1 SYS=$WORK/sysroot SRC=$WORK/src/qtwebengine-everywhere-src-$V BLD=$WORK/build
GN=$BLD/src/core/Release/aarch64  # Chromium's own build directory, inside Qt's
REL=https://releases.jolla.com/releases/5.2.0.22
ROO_REV=b28450316500c649ae77aff6caad8ee3e5f3cbd1  # RootGPT-YouTube/RooTitanium-SailfishOS, its 6.140.1 series
# ccache: the compiles are kept in $WORK/ccache (copy it home with the build); paths under
# $WORK count as relative, so the cache hits wherever $WORK is. The compiler is known by its
# Nix path (the hash names its exact build), not by hashing it on every call.
export CCACHE_DIR=$WORK/ccache CCACHE_BASEDIR=$WORK CCACHE_MAXSIZE=20G CCACHE_COMPILERCHECK=string:$TARGET_CLANG
# The language and ccache's own version count in the key too: the same here as on the rented machine,
# or its cache never hits. So Nix's tools go first in PATH, before the PC's of the same name.
unset LANG LANGUAGE LC_CTYPE LC_MESSAGES
nix=$(echo "$PATH" | tr : '\n' | grep '^/nix/store/' | paste -sd:)
export LC_ALL=C.UTF-8 PATH="$nix:$PATH"
case $(command -v ccache) in /nix/store/*) ;; *) echo "ccache is not the Nix shell's: $(command -v ccache)" >&2; exit 1 ;; esac
# pkg-config finds the phone's libraries only: Nix's own (nss and others, for the host tools) stay
# out, they are in PKG_CONFIG_HOST.
unset PKG_CONFIG_PATH
# This machine's own compiler, for the tools that run while building (host-tools.patch).
HOST_CC=$(command -v clang) HOST_CXX=$(command -v clang++)
export HOST_CC HOST_CXX
# Qt gives it to its own call of Chromium's ninja; run() calls that ninja without Qt.
NODEJS_EXECUTABLE=$(command -v node); export NODEJS_EXECUTABLE

sysroot() {
    # Repos in order of preference; the packages QtWebEngine builds against (Chum's spec) and all
    # they need, resolved from the repos' indexes, then unpacked.
    # $WORK/rpms/list of an earlier run is kept: same packages, no network once they are there.
    [ -f "$SYS/.fuyo-done" ] && { echo "sysroot: $SYS is there already (remove it to start again)"; return; }
    mkdir -p "$SYS" "$WORK/rpms"
    [ -s "$WORK/rpms/list" ] || python3 - "$WORK/rpms" "$REL/jolla/aarch64" "$REL/jolla-hw/adaptation-common/aarch64" \
        https://repo.sailfishos.org/obs/sailfishos:/chum:/testing/5.2_aarch64 <<'EOF' > "$WORK/rpms/list.new"
import gzip, re, sys, urllib.request, xml.etree.ElementTree as ET
want = """gcc glibc-devel libstdc++-devel libstdc++-static libatomic linux-glibc-devel
qt6-qtbase-devel qt6-qtbase-private-devel qt6-qtdeclarative-devel qt6-qtdeclarative-private-devel
qt6-qtwebchannel-devel qt6-qtpositioning-devel qt6-qtsvg-devel qt6-qtwebsockets-devel
libjpeg-devel droidmedia-devel gecko-camera-devel
pkgconfig(alsa) pkgconfig(dbus-1) pkgconfig(egl) pkgconfig(glesv2) pkgconfig(expat)
pkgconfig(fontconfig) pkgconfig(freetype2) pkgconfig(gbm) pkgconfig(glib-2.0) pkgconfig(harfbuzz)
pkgconfig(libcap) pkgconfig(libdrm) pkgconfig(libevent) pkgconfig(libpng) pkgconfig(libpulse)
pkgconfig(libudev) pkgconfig(libwebp) pkgconfig(nss) pkgconfig(opus) pkgconfig(xkbcommon)
pkgconfig(zlib) pkgconfig(vpx)""".split()
skip = re.compile(r"^(/|rpmlib\(|config\(|perl|python|cmake$|make$|bash$|systemd|filesystem$|setup$)")
N = "{http://linux.duke.edu/metadata/common}"; R = "{http://linux.duke.edu/metadata/rpm}"
pkgs, prov = {}, {}
for repo in sys.argv[2:]:
    md = urllib.request.urlopen(repo + "/repodata/repomd.xml").read().decode()
    primary = re.search(r'href="(repodata/[^"]*primary\.xml\.gz)"', md).group(1)
    for p in ET.fromstring(gzip.decompress(urllib.request.urlopen(repo + "/" + primary).read())).iter(N + "package"):
        name, arch = p.find(N + "name").text, p.find(N + "arch").text
        if arch not in ("aarch64", "noarch") or name in pkgs or name.endswith(("-debuginfo", "-debugsource")):
            continue
        fmt = p.find(N + "format")
        entries = lambda tag: [e.get("name") for e in fmt.findall(R + tag + "/" + R + "entry")]
        pkgs[name] = (repo + "/" + p.find(N + "location").get("href"), entries("requires"))
        for e in entries("provides"):
            prov.setdefault(e, name)
        for f in fmt.iter(N + "file"):
            prov.setdefault(f.text, name)
done, todo = set(), list(want)
while todo:
    w = todo.pop()
    name = w if w in pkgs else prov.get(w)
    if name is None:
        if w in want: sys.exit("not in the repos: " + w)
        continue
    if name in done: continue
    done.add(name)
    todo += [r for r in pkgs[name][1] if not skip.match(r)]
print("\n".join(sorted(pkgs[n][0] for n in done)))
EOF
    [ -s "$WORK/rpms/list" ] || mv "$WORK/rpms/list.new" "$WORK/rpms/list"
    echo "sysroot: $(wc -l < "$WORK/rpms/list") packages"
    while read -r url; do
        f=$WORK/rpms/${url##*/}
        [ -s "$f" ] || { curl -fsSL -o "$f.part" "$url" && mv "$f.part" "$f"; }
        (cd "$SYS" && rpm2cpio "$f" | cpio -idmu --quiet --no-absolute-filenames 2>/dev/null)
    done < "$WORK/rpms/list"
    # Absolute symlinks (libfoo.so -> /usr/lib64/libfoo.so.1) point into the sysroot instead.
    find "$SYS" -type l -lname '/*' | while read -r l; do ln -sfn "$SYS$(readlink "$l")" "$l"; done
    touch "$SYS/.fuyo-done"
    echo "sysroot: $(du -sh "$SYS" | cut -f1) in $SYS"
}

fetch() {
    mkdir -p "$WORK/src" && cd "$WORK/src"
    # .fuyo-patched: written after the last patch, so a stopped fetch is not taken for a done one.
    # It names the patches it was made with: a changed patch asks for a new tree.
    sum=$(cat "$HERE"/*.patch | sha256sum | cut -c1-16)
    if [ -f "$SRC/.fuyo-patched" ]; then
        [ "$(cat "$SRC/.fuyo-patched")" = "$sum" ] || { echo "fetch: the patches changed since $SRC was made: remove it and fetch again" >&2; exit 1; }
        echo "fetch: $SRC is there already (remove it to start again)"; return
    fi
    [ -d "$SRC" ] && { echo "fetch: $SRC is half patched: remove it and fetch again" >&2; exit 1; }
    t=qtwebengine-everywhere-src-$V.tar.xz
    [ -s "$t" ] || { curl -fL --retry 5 -C - -o "$t.part" "https://download.qt.io/official_releases/qtwebengine/6.140/$V/src/$t" && mv "$t.part" "$t"; }
    echo "41178e50c07c5c2d33e6852b7eca50a45124a492872fc0cad6ad056cb4e6f9d3  $t" | sha256sum -c -
    [ -d roo ] || git clone -q https://github.com/RootGPT-YouTube/RooTitanium-SailfishOS roo
    git -C roo checkout -q "$ROO_REV"
    echo "fetch: unpacking (a few minutes)"
    tar xJf "$t"
    cd "$SRC"
    # A patch that only fits roughly is an error: no fuzz.
    ap() { echo "fetch: ${1##*/}"; patch -sp1 --fuzz=0 --no-backup-if-mismatch < "$1"; }
    # RooTitanium: Sailfish's base (Rinigus', as Chum's), two fixes for its old kernel headers, the
    # chip's codecs to pages (0312), a renderer crash (0315); then the decoder, by its own script.
    # Its other patches: for GCC or qemu (0302-0306), its own rendering (0307, 0308: shared-gl.patch
    # here), web push and extensions (0309-0311, 0313, 0314, 0316-).
    r=../roo/packaging/qt6-qtwebengine-sfos
    for f in 0299 0300 0301 0312 0315; do ap "$(ls $r/patches-6.140/$f-*.patch)"; done
    BT=$SRC bash "$r/scripts/apply-droidmedia.sh" >/dev/null
    # Fuyō: the cameras through gecko-camera; AV1 in hardware only; the decoder on MediaTek;
    # Chromium's frames to Qt Quick through the phone's GPU driver; scrolling at the screen's rate
    for f in host-tools camera codecs droid-queue shared-gl scroll; do ap "$HERE/$f.patch"; done
    echo "$sum" > .fuyo-patched
    echo "fetch: sources ready in $SRC"
}

configure() {
    mkdir -p "$BLD/bin" "$BLD/lib/clang"
    # The phone's compiler, for cmake and Chromium's gn alike. Nix's clang leaves out the system
    # headers and the dynamic linker (its wrapper adds Nix's own), so they are given here; its
    # resource dir gets the usual lib/clang/18 place, where QtWebEngine reads the version.
    # Chromium links with its own --target (aarch64-linux-gnu), so the phone's GCC (crt files,
    # libgcc, libstdc++) is named outright.
    c=$SYS/usr/include/c++/13.4.0 t=aarch64-meego-linux-gnu r=$BLD/lib/clang/18
    ln -sfn "$CLANG_RESOURCE_DIR" "$r"
    for cc in clang clang++; do
        printf '#!/bin/sh\nexec %s "$@"\n' "$TARGET_CLANG/$cc --target=$t --sysroot=$SYS \
--gcc-install-dir=$SYS/usr/lib64/gcc/$t/13.4.0 \
-resource-dir=$r -isystem $c -isystem $c/$t -idirafter $SYS/usr/include \
-fuse-ld=lld -Wl,-dynamic-linker,/lib/ld-linux-aarch64.so.1" > "$BLD/bin/$t-$cc"
        chmod +x "$BLD/bin/$t-$cc"
    done
    cat > "$BLD/phone.cmake" <<EOF
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR aarch64)
set(CMAKE_SYSROOT $SYS)
set(CMAKE_C_COMPILER $BLD/bin/$t-clang)
set(CMAKE_CXX_COMPILER $BLD/bin/$t-clang++)
set(CMAKE_FIND_ROOT_PATH $SYS)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
set(ENV{PKG_CONFIG_SYSROOT_DIR} $SYS)
set(ENV{PKG_CONFIG_LIBDIR} $SYS/usr/lib64/pkgconfig:$SYS/usr/share/pkgconfig)
EOF
    # gn (Chromium's build generator) runs here: a cross build wants it made first, for this machine.
    [ -x "$BLD/install/bin/gn" ] || {
        cmake -S "$SRC/src/gn" -B "$WORK/gn" -G Ninja -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_INSTALL_PREFIX="$BLD/install" -DWEBENGINE_ROOT_SOURCE_DIR="$SRC"
        cmake --build "$WORK/gn" --target install
    }
    # Chum's options, but without QtPdf's own libraries (a page's PDF viewer is in the engine,
    # printing_and_pdf) and Rust (PNG and PDF fonts then go through their C++ code). NINJAFLAGS: Qt writes them
    # into its call of Chromium's ninja, which else takes all threads and stops at the first error.
    # TEST_udot: Qt tries the udot instruction without the -march libyuv gives its own files, and
    # then drops all of libyuv's NEON code (6.8.4 had it; it picks what the chip has when it runs).
    export NINJAFLAGS="${NINJAFLAGS:--k 0 -j $JOBS}"
    cmake -S "$SRC" -B "$BLD" -G Ninja -Wno-dev \
        -DCMAKE_TOOLCHAIN_FILE="$BLD/phone.cmake" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
        -DCMAKE_INSTALL_PREFIX=/usr -DQT_HOST_PATH="$QT_HOST_PATH" \
        -DQT_HOST_PATH_CMAKE_DIR="$QT_HOST_PATH/lib/cmake" \
        -DFEATURE_qtpdf_build=OFF -DFEATURE_webengine_rust_build=OFF \
        -DTEST_udot=ON -DFEATURE_webengine_arm64_udot_support=ON -DFEATURE_webengine_developer_build=OFF \
        -DFEATURE_webengine_embedded_build=OFF -DFEATURE_webengine_extensions=ON \
        -DFEATURE_webengine_kerberos=OFF -DFEATURE_webengine_native_spellchecker=OFF \
        -DFEATURE_webengine_printing_and_pdf=ON -DFEATURE_webengine_proprietary_codecs=ON \
        -DFEATURE_webengine_system_icu=OFF \
        -DFEATURE_webengine_system_ffmpeg=OFF -DFEATURE_webengine_webrtc=ON \
        -DFEATURE_webengine_ozone_x11=OFF -DFEATURE_qtwebengine_widgets_build=OFF \
        -DQT_BUILD_EXAMPLES=OFF -DQT_BUILD_TESTS=OFF
    # Caught here, not an hour later: the tools' compiler must not be the phone's.
    for f in host_toolchain v8_toolchain; do
        grep -qF "cxx = \"$HOST_CXX\"" "$BLD/src/core/$f/BUILD.gn" || { echo "configure: $f does not use $HOST_CXX" >&2; exit 1; }
    done
}

# run DIR TARGET...: ninja through all it can (-k 0). Failed because the memory ran out (the kernel
# killed a compiler)? Again with half the jobs, down to a few; any other error is final.
run() {
    d=$1 j=$JOBS n=1; shift
    while :; do
        log=$WORK/logs/build-$(date +%m%d-%H%M%S)-$(basename "$d")-$n.log
        echo "build: ninja -j $j $* in $d (log: $log)"
        { ninja -C "$d" -k 0 -j "$j" ${LOAD:+-l "$LOAD"} "$@" 2>&1 && r=0 || r=1; echo $r > "$log.rc"; } | tee "$log"
        [ "$(cat "$log.rc")" = 0 ] && return 0
        grep -E '^FAILED: |error: |Killed|signal 9' "$log" | sort -u > "$log.errors" || true
        echo "build: $(grep -c '^FAILED: ' "$log" || true) steps failed, errors in $log.errors" >&2
        grep -qE 'Killed|signal 9|SIGKILL|out of memory|bad_alloc' "$log" && [ "$j" -gt 2 ] || return 1
        j=$(((j + 1) / 2)) n=$((n + 1))
    done
}

build() {
    mkdir -p "$WORK/logs"
    # gn writes Chromium's build files, syncqt Qt's own headers: Qt orders both before its call.
    run "$BLD" run_core_NinjaReady sync_headers || exit 1
    # What our patches touch, and Qt's own src/core, first: our errors show early. A failure does
    # not stop the next pass, so that one run shows them all; a second `build` goes on from there.
    bad=
    first=$(cd "$GN" && {
        printf 'obj/media/filters/filters/filters_jumbo_%s.o\n' 1 2 3 4 5 6 7
        printf 'obj/media/capture/capture_lib/capture_lib_jumbo_%s.o\n' 1 2 3
        tr ' ' '\n' < obj/media/base/base.ninja | grep '^obj/media/base/.*\.o$'
        echo obj/third_party/blink/renderer/modules/media_capabilities/media_capabilities/media_capabilities_jumbo_1.o
        grep -oE 'obj/QtWebEngineCore/[A-Za-z0-9_]+\.o' obj/QtWebEngineCore.ninja
    } | sort -u)
    run "$GN" $first || bad=1
    run "$GN" QtWebEngineCore || bad=1         # Chromium: nearly all of the work
    run "$BLD" all || bad=1                    # the libraries, the process, the QML modules
    ccache -s | grep -E 'Hits|Misses' || true
    [ -z "$bad" ] || { echo "build: not complete, see $WORK/logs/*.errors" >&2; exit 1; }
    for f in lib64/libQt6WebEngineCore.so.$V lib64/libQt6WebEngineQuick.so.$V \
             lib64/libQt6WebEngineQuickDelegatesQml.so.$V; do
        [ -s "$BLD/$f" ] || { echo "build: no $BLD/$f" >&2; exit 1; }
    done
    echo "built: $BLD/lib64/libQt6WebEngineCore.so.$V"
}

stage() {
    I=$WORK/install S=$WORK/stage/usr/lib64/fuyo
    rm -rf "$I" "$WORK/stage" "$WORK/stage-devel"
    mkdir -p "$S/libexec" "$S/qml" "$WORK/stage-devel/usr/include/qt6"
    DESTDIR=$I cmake --install "$BLD" > "$WORK/logs/install.log"
    q=$(dirname "$(find "$I/usr" -type d -path '*qml/QtWebEngine')")
    p=$(find "$I/usr" -type f -name QtWebEngineProcess)
    for l in Core Quick QuickDelegatesQml; do
        cp "$I/usr/lib64/libQt6WebEngine$l.so.$V" "$S/"
        ln -s "libQt6WebEngine$l.so.$V" "$S/libQt6WebEngine$l.so.6"
    done
    cp "$p" "$S/libexec/"
    cp -r "$q/QtWebEngine" "$S/qml/"
    cp -r "$(dirname "$(find "$I/usr" -name qtwebengine_resources.pak)")" "$S/resources"
    cp -r "$(find "$I/usr" -type d -name qtwebengine_locales)" "$S/locales"
    cp -r "$I"/usr/include/qt6/QtWebEngine* "$WORK/stage-devel/usr/include/qt6/"
    # Each file looks for its neighbours from where it lies itself: a RUNPATH is not inherited.
    find "$S" -type f \( -name '*.so*' -o -name QtWebEngineProcess \) | while read -r f; do
        case ${f#"$S"/} in
            libexec/*) o='$ORIGIN/..' ;;
            qml/QtWebEngine/ControlsDelegates/*) o='$ORIGIN/../../..' ;;
            qml/*) o='$ORIGIN/../..' ;;
            *) o='$ORIGIN' ;;
        esac
        llvm-strip --strip-unneeded "$f"
        patchelf --set-rpath "$o" "$f"
        llvm-readelf -d "$f" | grep -qF "Library runpath: [$o]" || { echo "stage: RUNPATH of $f" >&2; exit 1; }
    done
    for f in libexec/QtWebEngineProcess qml/QtWebEngine/qmldir qml/QtWebEngine/plugins.qmltypes \
             qml/QtWebEngine/ControlsDelegates/qmldir resources/icudtl.dat resources/qtwebengine_resources.pak \
             locales/fr.pak; do
        [ -s "$S/$f" ] || { echo "stage: no $f" >&2; exit 1; }
    done
    echo "stage: $(du -sh "$S" | cut -f1) in $S"
}

[ $# -gt 0 ] || { sed -n '2,20p' "$0" | cut -c3-; exit 1; }
for s; do
    case $s in
        sysroot|fetch|configure|build|stage) "$s" ;;
        all) sysroot; fetch; configure; build; stage ;;
        *) echo "unknown step: $s" >&2; exit 1 ;;
    esac
done
