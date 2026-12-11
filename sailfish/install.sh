#!/bin/sh
# Fuyō on Sailfish OS: Chum, our Keel fork, the app. Needs developer mode (Settings → Developer tools). In the Terminal app:
#   devel-su sh -c "$(curl -fsSL https://raw.githubusercontent.com/apt-get-update/fuyo/master/sailfish/install.sh)"
set -e
app=fuyo
r=$(. /etc/os-release; echo "$VERSION_ID" | cut -d. -f1,2)_aarch64
repo() { ssu lr | grep -q " - $1 " || ssu ar "$1" "https://repo.sailfishos.org/obs/sailfishos:/$2/$r/"; }
repo chum chum
repo chum-testing chum:/testing
pkcon refresh
d=$(mktemp -d)
cd "$d"
curl -fsSL https://github.com/apt-get-update/shipwright-open/releases/download/keel-fork-36.2/keel-fork-36.2.tar | tar x
curl -fsSL "https://api.github.com/repos/apt-get-update/$app/releases/latest" | grep -o 'https://[^"]*aarch64\.rpm' | head -1 | xargs curl -fsSLO
pkcon -y install-local keel-fork-36.2/*.rpm "$app"-*.rpm
cd /
rm -rf "$d"
