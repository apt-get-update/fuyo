#!/bin/sh
# store.sh [plugin...]: zips of the Falkon extensions (扶揺 Fuyō) for store.kde.org, in dist/.
# One zip per extension, <name>-<version>.zip, holding only its folder (what Falkon's ocs:// install
# expects) and only the files git tracks. No argument: all of them.
set -eu
cd "$(dirname "$0")"
P=plugins
mkdir -p dist
# shellcheck disable=SC2046 # one word per folder
[ $# -gt 0 ] || set -- $(ls "$P")
for name; do
    v=$(sed -n 's/^X-Falkon-Version=//p' "$P/$name/metadata.desktop")
    out="$PWD/dist/$name-$v.zip"
    rm -f "$out"
    (cd "$P" && git ls-files -- "$name" | zip -q "$out" -@)
    echo "$out"
done
