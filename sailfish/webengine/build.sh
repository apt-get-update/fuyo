#!/bin/sh
# webengine/build.sh STEP...: Chum's QtWebEngine 6.8.4 with RooTitanium's droidmedia video decoder
# (hardware H.264, H.265, VP9) and the phone's cameras, cross-built for the phone (aarch64) with clang.
# It enters the Nix shell next to it by itself (shell.nix: the host tools, pinned).
#   sysroot    the phone's headers and libraries, from Jolla's and Chum's RPMs  ($WORK/sysroot)
#   fetch      Qt's source, Chum's patches, RooTitanium's decoder, our camera   ($WORK/src)
#   configure  cmake                                                            ($WORK/build)
#   build      libQt6WebEngineCore only (drops in for Chum's; QtPdf, Quick and the process stay
#              Chum's): hours the first time, minutes after a change
#   all        the four in a row
#   closure H  after a build on host H (same $WORK path there): copy the Nix shell's tools back
#              from it, so they are not built again here (the Qt host tools: about 1 h)
# Env: WORK (default sailfish/webengine/.work, about 30 GB), JOBS (default: all threads).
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
V=6.8.4 SYS=$WORK/sysroot SRC=$WORK/src/qtwebengine-everywhere-src-$V BLD=$WORK/build
REL=https://releases.jolla.com/releases/5.2.0.22
CHUM_REV=370246f  # sailfishos-chum/qt6-qtwebengine "Update to version 6.8.4"
ROO_REV=8765b7f   # RootGPT-YouTube/RooTitanium-SailfishOS 3.2-3
# ccache: the compiles are kept in $WORK/ccache (copy it home with the build); paths under
# $WORK count as relative, so the cache hits wherever $WORK is. The compiler is known by its
# Nix path (the hash names its exact build), not by hashing it on every call.
export CCACHE_DIR=$WORK/ccache CCACHE_BASEDIR=$WORK CCACHE_MAXSIZE=20G CCACHE_COMPILERCHECK=string:$TARGET_CLANG
# pkg-config finds the phone's libraries only: Nix's own (nss and others, for the host tools) stay
# out, they are in PKG_CONFIG_HOST.
unset PKG_CONFIG_PATH

sysroot() {
    # Repos in order of preference; the packages QtWebEngine builds against (Chum's spec) and all
    # they need, resolved from the repos' indexes, then unpacked.
    mkdir -p "$SYS" "$WORK/rpms"
    python3 - "$WORK/rpms" "$REL/jolla/aarch64" "$REL/jolla-hw/adaptation-common/aarch64" \
        https://repo.sailfishos.org/obs/sailfishos:/chum:/testing/5.2_aarch64 <<'EOF' > "$WORK/rpms/list"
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
    echo "sysroot: $(wc -l < "$WORK/rpms/list") packages"
    while read -r url; do
        f=$WORK/rpms/${url##*/}
        [ -s "$f" ] || curl -fsSL -o "$f" "$url"
        (cd "$SYS" && rpm2cpio "$f" | cpio -idmu --quiet --no-absolute-filenames 2>/dev/null)
    done < "$WORK/rpms/list"
    # Absolute symlinks (libfoo.so -> /usr/lib64/libfoo.so.1) point into the sysroot instead.
    find "$SYS" -type l -lname '/*' | while read -r l; do ln -sfn "$SYS$(readlink "$l")" "$l"; done
    echo "sysroot: $(du -sh "$SYS" | cut -f1) in $SYS"
}

fetch() {
    mkdir -p "$WORK/src" && cd "$WORK/src"
    t=qtwebengine-everywhere-opensource-src-$V.tar.xz
    [ -s "$t" ] || curl -fL -o "$t" "https://download.qt.io/archive/qt/6.8/$V/submodules/$t"
    echo "0aa96bb91536df945e28a605e4b1dec29bbd4a25ea1a387aa97ea075343c6347  $t" | sha256sum -c -
    [ -d chum ] || git clone -q https://github.com/sailfishos-chum/qt6-qtwebengine chum
    git -C chum checkout -q "$CHUM_REV"
    [ -d roo ] || git clone -q https://github.com/RootGPT-YouTube/RooTitanium-SailfishOS roo
    git -C roo checkout -q "$ROO_REV"
    # .fuyo-patched: written after the last patch, so a stopped fetch is not taken for a done one.
    [ -f "$SRC/.fuyo-patched" ] && { echo "fetch: $SRC is there already (remove it to start again)"; return; }
    [ -d "$SRC" ] && { echo "fetch: $SRC is half patched: remove it and fetch again" >&2; exit 1; }
    echo "fetch: unpacking (a few minutes)"
    tar xJf "$t"
    cd "$SRC"
    # Chum's spec, %prep (same patches, same order)
    p=../chum/rpm
    (cd src/3rdparty/chromium && patch -sp2 < "../../../$p/qtwebengine-fix-build-on-SFOS-Comment-out-GL-includes.patch")
    for f in SIOCGSTAMP aarch64-new-stat fix-build fix-arm-build; do patch -sp1 < "$p/qtwebengine-$f.patch"; done
    sed -i -e '/toolprefix = /d' -e 's/\${toolprefix}//g' src/3rdparty/chromium/build/toolchain/linux/BUILD.gn
    # RooTitanium: the old kernel headers' fixes, then the decoder (its own script, pointed here)
    r=../roo/packaging/qt6-qtwebengine-sfos
    for f in 0300 0301; do patch -sp1 < "$(ls $r/patches/$f-*.patch)"; done
    BT=$SRC bash "$r/scripts/apply-droidmedia.sh" >/dev/null
    # RooTitanium's later fixes: a renderer crash (0315, as is), the chip's codecs to pages
    # (0312: powerEfficient and H.265, reworked for Chromium 122 in codecs.patch)
    patch -sp1 < "$r/patches-6.140/0315-rootitanium-parser-staccato-sigsegv.patch"
    patch -sp1 < "$HERE/codecs.patch"
    # Fuyō: the phone's cameras through gecko-camera (camera.patch, next to this script)
    patch -sp1 < "$HERE/camera.patch"
    # Fuyō: hardware decoding on this phone: init the binder threads, take the frames from the
    # codec's buffer queue (droid-queue.patch; the data callback gives nothing on the MediaTek decoder)
    patch -sp1 < "$HERE/droid-queue.patch"
    touch .fuyo-patched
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
    # Chum's options.
    cmake -S "$SRC" -B "$BLD" -G Ninja -Wno-dev \
        -DCMAKE_TOOLCHAIN_FILE="$BLD/phone.cmake" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
        -DCMAKE_INSTALL_PREFIX=/usr -DQT_HOST_PATH="$QT_HOST_PATH" \
        -DQT_HOST_PATH_CMAKE_DIR="$QT_HOST_PATH/lib/cmake" \
        -DFEATURE_qtpdf_build=ON -DFEATURE_webengine_developer_build=OFF \
        -DFEATURE_webengine_embedded_build=OFF -DFEATURE_webengine_extensions=ON \
        -DFEATURE_webengine_kerberos=OFF -DFEATURE_webengine_native_spellchecker=OFF \
        -DFEATURE_webengine_printing_and_pdf=ON -DFEATURE_webengine_proprietary_codecs=ON \
        -DFEATURE_webengine_system_icu=OFF -DFEATURE_webengine_system_libevent=ON \
        -DFEATURE_webengine_system_ffmpeg=OFF -DFEATURE_webengine_webrtc=ON \
        -DFEATURE_webengine_ozone_x11=OFF -DFEATURE_qtwebengine_widgets_build=OFF \
        -DFEATURE_qtpdf_widgets_build=OFF -DQT_BUILD_EXAMPLES=OFF -DQT_BUILD_TESTS=OFF
}

build() { cmake --build "$BLD" --target WebEngineCore --parallel "$JOBS"; ccache -s | grep -E 'Hits|Misses'; echo "built: $BLD/lib64/libQt6WebEngineCore.so.$V"; }

[ $# -gt 0 ] || { sed -n '2,12p' "$0" | cut -c3-; exit 1; }
for s; do
    case $s in
        sysroot|fetch|configure|build) "$s" ;;
        all) sysroot; fetch; configure; build ;;
        *) echo "unknown step: $s" >&2; exit 1 ;;
    esac
done
