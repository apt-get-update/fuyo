#!/bin/sh
# build.sh [PHONE]: 扶揺 Fuyō for Sailfish OS (aarch64), built on this machine as Ryūgin is:
# Arch's aarch64 compiler, the Sailfish SDK target's Qt headers, Ryūgin's .sysroot/ (the
# phone's libraries) and .keel/ (Keel's SailfishApp). QtWebEngine and Qt 6.8's own moc come
# from Chum testing's RPMs, unpacked into .root/; moc runs under qemu-aarch64-static.
#   build.sh                 build ./fuyo
#   build.sh PHONE           and copy it with qml/ (and .root/) to ~/fuyo-dev there (dev.sh runs it)
#   build.sh rpm             and the package, RPMS/fuyo-*.aarch64.rpm
#   build.sh install PHONE   and install the package there (devel-su asks for the password),
#                            then asks to remove the copy left on the phone
# Env: RYUGIN (~/Projects/git.neptune.one/dragon/ryugin), SDK (~/SailfishOS).
set -e
cd "$(dirname "$0")"
RYUGIN=${RYUGIN:-$HOME/Projects/git.neptune.one/dragon/ryugin}
S=${SDK:-$HOME/SailfishOS}/mersdk/targets/SailfishOS-5.1.0.11-aarch64.default
L=$RYUGIN/.sysroot K=$RYUGIN/.keel W=$PWD/.root Q=$S/usr/include/qt6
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
inc="-I$Q -I$W/usr/include/qt6 -I$K/usr/include/keel/sailfishapp -Isrc"
for d in src/*/ src/*/*/; do inc="$inc -I$d"; done
for m in QtCore QtGui QtQml QtQuick QtDBus QtSql QtNetwork QtConcurrent; do inc="$inc -I$Q/$m"; done
for m in QtWebEngineQuick QtWebEngineCore QtWebChannel QtWebChannelQuick; do inc="$inc -I$W/usr/include/qt6/$m"; done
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
for c in src/*.cpp src/*/*.cpp src/*/*/*.cpp .moc/*.cpp; do
    stale "$(obj "$c")" && echo "$c $(obj "$c")"
done | xargs -r -P "$J" -n 2 sh -c '$0 -MMD -c "$1" -o "$2"' "$CXX"
objs=$(for c in src/*.cpp src/*/*.cpp src/*/*/*.cpp .moc/*.cpp; do obj "$c"; done)
relink=
for o in $objs; do [ fuyo -nt "$o" ] || { relink=1; break; }; done
# shellcheck disable=SC2086 # $objs: one word per file
[ -z "$relink" ] || aarch64-linux-gnu-g++ $objs -o fuyo \
    --sysroot="$L" -B"$L/usr/lib64" -L"$L/usr/lib64" -L"$W/usr/lib64" -L"$K/usr/lib64" \
    -Wl,-rpath-link,"$L/usr/lib64" -Wl,-rpath-link,"$W/usr/lib64" \
    -lkeel-sailfishapp -lQt6WebEngineQuick -lQt6WebEngineCore -lQt6WebChannelQuick -lQt6WebChannel -lQt6Quick -lQt6Qml -lQt6Gui -lQt6Sql \
    -lQt6DBus -lQt6Network -lQt6Concurrent -lQt6Core -static-libstdc++ -static-libgcc \
    -pie -Wl,-z,relro,-z,now,-z,noexecstack
elf=$(readelf -hld --dyn-syms -W fuyo)
# No __*_chk check: FORTIFY is on, but Fuyō (Qt code) makes no raw memcpy/strcpy calls to wrap.
for want in 'Type: *DYN' 'GNU_RELRO' 'BIND_NOW\|FLAGS.*NOW' '__stack_chk_fail'; do
    echo "$elf" | grep -q "$want" || echo "hardening KO: no $want in fuyo" >&2
done
echo "$elf" | grep GNU_STACK | grep -q RWE && echo "hardening KO: executable stack" >&2
echo "built: $PWD/fuyo"

if [ "$1" = rpm ] || [ "$1" = install ]; then
    command -v rpmbuild >/dev/null || { echo "install rpm-tools" >&2; exit 1; }
    rpmbuild -bb --target aarch64-linux --nodeps --quiet \
        --define "_topdir $PWD/.rpmbuild" --define "_rpmdir $PWD/RPMS" --define "src $PWD" \
        --define "_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm" \
        --define "debug_package %{nil}" --define "__os_install_post %{nil}" \
        --define "_binary_payload w9.gzdio" --define "_rpmformat 4" fuyo.spec
    rm -rf .rpmbuild
    rpm=$(ls -t RPMS/fuyo-*.aarch64.rpm | head -1)
    echo "built: $PWD/$rpm"
    [ "$1" = install ] || exit 0
    [ -n "$2" ] || { echo "usage: $0 install PHONE" >&2; exit 1; }
    scp "$rpm" "$2:"
    # Fuyō closed first (its files changed under it, the home screen crashed with it), waited
    # for up to 5 s (the phone has pgrep, no pkill).
    ssh "$2" 'p=$(pgrep -f "^/usr/bin/fuyo") && kill $p && for i in 1 2 3 4 5 6 7 8 9 10; do
        pgrep -f "^/usr/bin/fuyo" >/dev/null || break; sleep 0.5; done' || true
    # Chum and its testing repo (QtWebEngine 6.8) for the phone's own release, once (as Ryūgin).
    ssh -t "$2" "devel-su sh -c '. /etc/os-release; r=\$(echo \$VERSION_ID | cut -d. -f1,2)_aarch64
        ssu lr | grep -q chum:/testing/\$r/ || { ssu ar chum https://repo.sailfishos.org/obs/sailfishos:/chum/\$r/
            ssu ar chum-testing https://repo.sailfishos.org/obs/sailfishos:/chum:/testing/\$r/; pkcon -y refresh; }
        pkcon -y install-local $(basename "$rpm")'"
    # The package copied over stays in the phone's home: asked, then gone.
    printf 'Remove %s from %s? [Y/n] ' "$(basename "$rpm")" "$2"
    read -r a
    case $a in [nN]*) ;; *) ssh "$2" "rm $(basename "$rpm")" && echo removed ;; esac
    exit 0
fi

[ -n "$1" ] || exit 0
tar cf - fuyo qml data translations/*.qm dev.sh | ssh "$1" 'rm -rf fuyo-dev/qml fuyo-dev/data && mkdir -p fuyo-dev && tar xf - -C fuyo-dev'
# QtWebEngine for a phone without the package (pkcon install qt6-qtwebengine makes it moot).
ssh "$1" '[ -e /usr/lib64/libQt6WebEngineQuick.so.6 ] || [ -e fuyo-dev/root/usr/lib64/libQt6WebEngineQuick.so.6 ]' ||
    tar cf - .root/usr/lib64 .root/usr/share/qt6/resources .root/usr/share/qt6/translations |
        ssh "$1" 'tar xf - -C fuyo-dev && mv fuyo-dev/.root fuyo-dev/root'
echo "on $1: ~/fuyo-dev (sh ~/fuyo-dev/dev.sh)"
