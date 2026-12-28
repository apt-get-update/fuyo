#!/bin/sh
# build.sh [PHONE]: 扶揺 Fuyō for Sailfish OS (aarch64), built on this machine as Ryūgin is:
# Arch's aarch64 compiler, the Sailfish SDK target's Qt headers, Ryūgin's .sysroot/ (the
# phone's libraries) and .keel/ (Keel's SailfishApp). QtWebEngine and Qt 6.8's own moc come
# from Chum testing's RPMs, unpacked into .root/; moc runs under qemu-aarch64-static.
#   build.sh                 build ./fuyo
#   build.sh PHONE           and copy it with qml/ (and .root/) to ~/fuyo-dev there (dev.sh runs it)
#   build.sh rpm             and the packages, RPMS/fuyo-*.aarch64.rpm and fuyo-webengine (from
#                            webengine/build.sh's core: WORK= its work folder, as there)
#   build.sh reef            and check the package as Reef's review does (no upload yet)
#   build.sh install PHONE   and install them there (PHONE: its ssh name; devel-su asks
#                            for the password)
# Env: RYUGIN (~/Projects/git.neptune.one/dragon/ryugin), SDK (~/SailfishOS).
set -e
cd "$(dirname "$0")"
RYUGIN=${RYUGIN:-$HOME/Projects/git.neptune.one/dragon/ryugin}
S=${SDK:-$HOME/SailfishOS}/mersdk/targets/SailfishOS-5.1.0.11-aarch64.default
L=$RYUGIN/.sysroot K=$RYUGIN/.keel W=$PWD/.root Q=$S/usr/include/qt6
# Fuyō's own engine, as webengine/build.sh stage leaves it (or make webengine-cloud-unpack).
N=${WORK:-$PWD/webengine/.work} E=$N/stage/usr/lib64/fuyo NI=$N/stage-devel/usr/include/qt6
[ -e "$E/libQt6WebEngineCore.so.6" ] || { echo "no engine in $E: make webengine-cloud-unpack in dragon/, or webengine/build.sh all" >&2; exit 1; }
[ -e "$L/lib/ld-linux-aarch64.so.1" ] && [ -e "$K/usr/lib64/libkeel-sailfishapp.so" ] ||
    { echo "build Ryūgin's Sailfish package once first (its .sysroot and .keel)" >&2; exit 1; }
command -v qemu-aarch64-static >/dev/null || { echo "install qemu-user-static (moc runs under it)" >&2; exit 1; }

if [ ! -e "$W/usr/lib64/qt6/libexec/moc" ]; then
    B=https://repo.sailfishos.org/obs/sailfishos:/chum:/testing/5.2_aarch64
    primary=$(curl -fsSL "$B/repodata/repomd.xml" | grep -o 'repodata/[^"]*primary.xml.gz')
    curl -fsSL "$B/$primary" | gzip -d > .primary.xml
    mkdir -p "$W"
    for p in qt6-qtwebengine qt6-qtwebengine-devel qt6-qtpdf qt6-qtpdf-devel qt6-qtwebchannel \
        qt6-qtwebchannel-devel qt6-qtpositioning qt6-qtpositioning-devel libevent qt6-qtbase-devel; do
        loc=$(awk -v n="<name>$p</name>" 'index($0, n) { f = 1 } f && /<location href=/ { sub(/.*href="/, ""); sub(/".*/, ""); print; exit }' .primary.xml)
        echo "$p: $loc"
        curl -fsSL "$B/$loc" | (cd "$W" && rpm2cpio - | cpio -idmu --quiet)
    done
    rm .primary.xml
fi

# moc and the compiler on every core, each file again only when it or a header it reads
# changed (-MMD's .d files); a change of flags builds everything again.
# The translations (Falkon's, Jolla's browser's and Ryūgin's words, then Fuyō's own, drafts left
# "unfinished" until checked in Linguist, shipped meanwhile): after a
# change to the texts, lupdate qml src -ts translations/fuyo-fr.ts translations/fuyo-ja.ts
for t in translations/fuyo-*.ts; do
    [ "$t" -nt "${t%.ts}.qm" ] && lrelease -silent "$t" -qm "${t%.ts}.qm"
done

J=$(nproc)
mkdir -p .moc .obj
heads=$(grep -l Q_OBJECT src/*.h src/*/*.h src/*/*/*.h) # every class with signals or QML calls
for m in .moc/*.cpp; do # a header no longer a QObject: its moc goes
    [ -e "$m" ] && ! echo "$heads" | grep -q "/$(basename "$m" .cpp | sed 's/^moc_//').h$" && rm "$m"
done
for h in $heads; do
    m=.moc/moc_$(basename "$h" .h).cpp
    [ "$m" -nt "$h" ] || echo "$h $m"
done | xargs -r -P "$J" -n 2 sh -c 'qemu-aarch64-static -L "$0" "$1" -I"$2" "$3" -o "$4"' "$L" "$W/usr/lib64/qt6/libexec/moc" "$Q"
# src/: Fuyō's own code; src/<folder>/: Falkon's code, in Falkon's own folders (src/lib/<folder>).
inc="-I$NI -I$NI/QtWebEngineQuick -I$NI/QtWebEngineCore -I$Q -I$W/usr/include/qt6 -I$K/usr/include/keel/sailfishapp -Isrc"
for d in src/*/ src/*/*/; do inc="$inc -I$d"; done
for m in QtCore QtGui QtQml QtQuick QtDBus QtSql QtNetwork QtConcurrent; do inc="$inc -I$Q/$m"; done
for m in QtWebChannel QtWebChannelQuick; do inc="$inc -I$W/usr/include/qt6/$m"; done
V=$(sed -n 's/^Version: *//p' fuyo.spec) # the About's version
# Hardening as distributions build: stack protector, FORTIFY, bounds-checked std containers.
harden="-fstack-protector-strong -fstack-clash-protection -D_FORTIFY_SOURCE=2 -D_GLIBCXX_ASSERTIONS"
CXX="aarch64-linux-gnu-g++ --sysroot=$S -std=c++17 -O2 -fPIC $harden -Wno-psabi -Wno-sfinae-incomplete -DFUYO_VERSION=\"$V\" $inc"
[ "$(cat .obj/flags 2>/dev/null)" = "$CXX" ] || { rm -f .obj/*; echo "$CXX" > .obj/flags; }
stale() { # $1 the object: missing, or older than a file its .d names
    [ -e "$1" ] && [ -e "${1%.o}.d" ] || return 0
    for f in $(sed -e 's/^[^:]*://' -e 's/\\$//' "${1%.o}.d"); do [ "$f" -nt "$1" ] && return 0; done
    return 1
}
obj() { echo ".obj/$(echo "$1" | tr / _ | sed 's/^_*//').o"; }
# Compile with a bar; any error stops the build.
todo=$(for c in src/*.cpp src/*/*.cpp src/*/*/*.cpp .moc/*.cpp; do
    if stale "$(obj "$c")"; then echo "$c $(obj "$c")"; fi; done)
rm -f .obj/failed
[ -z "$todo" ] || echo "$todo" | xargs -r -P "$J" -n 2 sh -c '$0 -MMD -c "$1" -o "$2" && echo "$1" || touch .obj/failed' "$CXX" |
    awk -v total="$(echo "$todo" | grep -c .)" '
        { n++; w = int(30 * n / total)
          printf "\r[%s%s] %d/%d %-40s", substr(bar, 1, w), substr(dots, 1, 30 - w), n, total, substr($0, 1, 40); fflush() }
        BEGIN { bar = "##############################"; dots = ".............................." }
        END { if (n) print "" }'
[ ! -e .obj/failed ] || { rm .obj/failed; echo "build stopped: the compiler's errors are above" >&2; exit 1; }
objs=$(for c in src/*.cpp src/*/*.cpp src/*/*/*.cpp .moc/*.cpp; do obj "$c"; done)
relink=
for o in $objs; do [ fuyo -nt "$o" ] || { relink=1; break; }; done
# shellcheck disable=SC2086 # $objs: one word per file
[ -z "$relink" ] || aarch64-linux-gnu-g++ $objs -o fuyo \
    --sysroot="$L" -B"$L/usr/lib64" -L"$E" -L"$L/usr/lib64" -L"$W/usr/lib64" -L"$K/usr/lib64" \
    -Wl,-rpath-link,"$E" -Wl,-rpath-link,"$L/usr/lib64" -Wl,-rpath-link,"$W/usr/lib64" \
    -lkeel-sailfishapp -l:libQt6WebEngineQuick.so.6 -l:libQt6WebEngineCore.so.6 -lQt6WebChannelQuick -lQt6WebChannel -lQt6Quick -lQt6Qml -lQt6Gui -lQt6Sql \
    -lQt6DBus -lQt6Network -lQt6Concurrent -lQt6Core -static-libstdc++ -static-libgcc \
    -pie -Wl,-z,relro,-z,now,-z,noexecstack -Wl,-rpath,/usr/lib64/fuyo # fuyo-webengine
elf=$(readelf -hld --dyn-syms -W fuyo)
# No __*_chk check: FORTIFY is on, but Fuyō (Qt code) makes no raw memcpy/strcpy calls to wrap.
for want in 'Type: *DYN' 'GNU_RELRO' 'BIND_NOW\|FLAGS.*NOW' '__stack_chk_fail'; do
    echo "$elf" | grep -q "$want" || echo "hardening KO: no $want in fuyo" >&2
done
echo "$elf" | grep GNU_STACK | grep -q RWE && echo "hardening KO: executable stack" >&2
echo "built: $PWD/fuyo"

if [ "$1" = rpm ] || [ "$1" = install ] || [ "$1" = reef ]; then
    command -v rpmbuild >/dev/null || { echo "install rpm-tools" >&2; exit 1; }
    rpmb() { # $1 the spec, then defines
        s=$1; shift
        rpmbuild -bb --target aarch64-linux --nodeps --quiet \
            --define "_topdir $PWD/.rpmbuild" --define "_rpmdir $PWD/RPMS" --define "src $PWD" \
            --define "_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm" \
            --define "debug_package %{nil}" --define "__os_install_post %{nil}" \
            --define "_binary_payload w9.gzdio" --define "_rpmformat 4" "$@" "$s"
        rm -rf .rpmbuild
    }
    rpmb fuyo.spec
    rpm=$(ls -t RPMS/fuyo-[0-9]*.aarch64.rpm | head -1)
    echo "built: $PWD/$rpm"
    # fuyo-webengine: made again only when the engine or its spec changed.
    w=$(sed -n 's/^\(Version\|Release\): *//p' webengine/fuyo-webengine.spec | paste -sd-)
    wrpm=RPMS/fuyo-webengine-$w.aarch64.rpm
    if [ ! -s "$wrpm" ] || [ "$E/libQt6WebEngineCore.so.6" -nt "$wrpm" ] || [ webengine/fuyo-webengine.spec -nt "$wrpm" ]; then
        [ -s "$N/notices/chromium-credits.txt" ] || { echo "no licence texts in $N/notices: webengine/notices.sh makes them" >&2; exit 1; }
        rpmb webengine/fuyo-webengine.spec --define "stage $N/stage" --define "notices $N/notices"
    fi
    echo "built: $PWD/$wrpm"
    if [ "$1" = reef ]; then
        # Reef's checks: no scriptlets, files only in the app's paths.
        [ -z "$(rpm -qp --scripts "$rpm")" ] || { echo "reef: scriptlets left" >&2; exit 1; }
        bad=$(rpm -qpl "$rpm" | grep -vE '^/usr/(bin/fuyo|share/fuyo(/.*)?|share/applications/fuyo\.desktop|share/icons/hicolor/[0-9]+x[0-9]+/apps/fuyo\.png)$' || true)
        [ -z "$bad" ] || { echo "reef: files outside the app's paths: $bad" >&2; exit 1; }
        echo "reef: passes the local checks"; exit 0
    fi
    [ "$1" = install ] || exit 0
    [ -n "$2" ] || { echo "usage: $0 install PHONE" >&2; exit 1; }
    # Skip fuyo-webengine if the phone has this version.
    ssh "$2" rpm -q "fuyo-webengine-$w" >/dev/null 2>&1 && wrpm=
    scp "$rpm" $wrpm "$2:"
    # Closing it by signal crashes the home screen: the user swipes it away first.
    ! ssh "$2" pgrep -f "'^/usr/bin/fuyo( |\$)'" >/dev/null || { echo "Fuyō is open on $2: swipe it away, then install again" >&2; exit 1; }
    # Chum's repos, as install.sh adds them.
    ssh -t "$2" "devel-su sh -c 'new=; repo() { ssu lr | grep -q \" - \$1 \" || { ssu ar \$1 \"https://repo.sailfishos.org/obs/sailfishos:/\$2/%(releaseMajorMinor)_%(arch)/\"; new=1; }; }
        repo sailfishos-chum chum; repo sailfishos-chum-testing chum:/testing; [ -z \"\$new\" ] || pkcon refresh
        pkcon -y install-local $(basename "$rpm") ${wrpm##*/}'"
    ssh "$2" "rm $(basename "$rpm") ${wrpm##*/}"
    echo "installed on $2: start Fuyō from the app grid"
    exit 0
fi

[ -n "$1" ] || exit 0
tar cf - fuyo qml data icons/172.png translations/*.qm dev.sh | ssh "$1" 'rm -rf fuyo-dev/qml fuyo-dev/data && mkdir -p fuyo-dev && tar xf - -C fuyo-dev'
# QtWebEngine for a phone without the package (pkcon install qt6-qtwebengine makes it moot).
ssh "$1" '[ -e /usr/lib64/libQt6WebEngineQuick.so.6 ] || [ -e fuyo-dev/root/usr/lib64/libQt6WebEngineQuick.so.6 ]' ||
    tar cf - .root/usr/lib64 .root/usr/share/qt6/resources .root/usr/share/qt6/translations |
        ssh "$1" 'tar xf - -C fuyo-dev && mv fuyo-dev/.root fuyo-dev/root'
echo "on $1: ~/fuyo-dev (sh ~/fuyo-dev/dev.sh)"
