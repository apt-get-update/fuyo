#!/bin/sh
# Fuyō on Sailfish OS: Chum, our Keel fork, the app. Needs developer mode (Settings → Developer tools). In the Terminal app:
#   devel-su sh -c "$(curl -fsSL https://raw.githubusercontent.com/apt-get-update/fuyo/master/sailfish/install.sh)"
set -e
app=fuyo
[ "$(id -u)" = 0 ] || { echo "run it with devel-su (the line above)" >&2; exit 1; }
[ "$(uname -m)" = aarch64 ] || { echo "$app is built for aarch64 phones only" >&2; exit 1; }
# Chum's repos, as Chum names them; ssu fills in the release.
new=
repo() { ssu lr | grep -q " - $1 " || { ssu ar "$1" "https://repo.sailfishos.org/obs/sailfishos:/$2/%(releaseMajorMinor)_%(arch)/"; new=1; }; }
repo sailfishos-chum chum
repo sailfishos-chum-testing chum:/testing
[ -z "$new" ] || pkcon refresh
d=$(mktemp -d)
cd "$d"
# The newest Keel fork release, then the app's. Only the download links: the release notes hold other URLs.
assets() { grep -o '"browser_download_url": *"[^"]*"' | cut -d'"' -f4; }
keel=$(curl -fsSL https://api.github.com/repos/apt-get-update/shipwright-open/releases | assets | grep '/keel-fork-[^/]*\.tar$' | head -1) || true
[ -n "$keel" ] || { echo "no Keel package found on GitHub: try again in a while" >&2; exit 1; }
curl -fsSLO "$keel"
tar xf "${keel##*/}"
# Keel comes from the fork's tar alone: the copies in the app's release are for Harpoon, and an older one beside it breaks the install.
urls=$(curl -fsSL "https://api.github.com/repos/apt-get-update/$app/releases/latest" | assets | grep 'aarch64\.rpm$' | grep -v '/shipwright-keel-') || true
[ -n "$urls" ] || { echo "no $app package found on GitHub: try again in a while" >&2; exit 1; }
for u in $urls; do curl -fsSLO "$u"; done
# Only what is new or newer: rpm refuses the same or an older version.
rpms=
for f in keel-fork-*/*.rpm ./*.rpm; do rpm -U --test --nodeps "$f" >/dev/null 2>&1 && rpms="$rpms $f"; done
[ -n "$rpms" ] || { cd /; rm -rf "$d"; echo "$app is up to date"; exit 0; }
# shellcheck disable=SC2086 # one word per file
pkcon -y install-local $rpms
cd /
rm -rf "$d"
echo "$app installed: start it from the app grid"
