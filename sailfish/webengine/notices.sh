#!/bin/sh
# notices.sh OUT: the licence texts that go into fuyo-webengine: Qt's, Chromium's, and the credits of
# every library built into the engine (Chromium's own licenses.py, from the configured build).
# Env: WORK, as build.sh. Run it in build.sh's Nix shell, after configure.
set -e
here=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$here/.work} V=6.140.1
SRC=$WORK/src/qtwebengine-everywhere-src-$V OUT=$1
[ -n "$OUT" ] || { sed -n '2,4p' "$0" | cut -c3-; exit 1; }
mkdir -p "$OUT"
cp "$here/NOTICE" "$SRC/LICENSE.Chromium" "$SRC/LICENSES/GPL-3.0-only.txt" "$SRC/LICENSES/LGPL-3.0-only.txt" "$OUT/"
gn=$(find "$WORK/build/install/bin/gn" "$WORK/build" -name gn -type f -perm -u+x 2>/dev/null | head -1)
out=$(dirname "$(find "$WORK/build/src/core" -maxdepth 4 -name args.gn | head -1)")
cd "$out"
# The templates are Qt's (its documentation's): plain names and texts, one after another.
printf '{{entries}}\n' > "$OUT/.file.tmpl"
printf '==== {{name}} ====\n{{url}}\n{{license-type}}\n\n{{license}}\n\n' > "$OUT/.entry.tmpl"
python3 "$SRC/src/3rdparty/chromium/tools/licenses/licenses.py" --file-template "$OUT/.file.tmpl" --entry-template "$OUT/.entry.tmpl" \
    --gn-binary "$gn" --gn-target :QtWebEngineCore --gn-out-dir "$out" credits "$OUT/chromium-credits.txt"
rm "$OUT/.file.tmpl" "$OUT/.entry.tmpl"
# In one text, for Fuyō's About page.
(cd "$OUT" && for f in NOTICE GPL-3.0-only.txt LGPL-3.0-only.txt LICENSE.Chromium chromium-credits.txt; do cat "$f"; printf '\n\n'; done > licences.txt)
echo "notices: $(grep -c '^==== ' "$OUT/chromium-credits.txt") libraries credited in $OUT"
