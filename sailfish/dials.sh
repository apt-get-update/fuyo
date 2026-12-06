#!/bin/sh
# dials.sh PHONE [dev]: the desktop Falkon's Speed Dial (its dials and their "[Folder] Name"
# titles in settings.ini, the startpage plugin's order in startpage.json) to Fuyō on PHONE, in
# place of its own; with "dev", to the test copy (~/fuyo-dev). The phone's last one is kept as
# startpage.json.bak. Env: FALKON (~/.config/falkon/profiles/default).
set -e
[ -n "$1" ] || { echo "usage: dials.sh PHONE [dev]" >&2; exit 1; }
P=${FALKON:-$HOME/.config/falkon/profiles/default}
command -v jq >/dev/null || { echo "install jq" >&2; exit 1; }
if [ "$2" = dev ]; then D=fuyo-dev/home/data/dragon/fuyo app='[f]uyo-dev/fuyo'
else D=.local/share/dragon/fuyo app='/usr/bin/[f]uyo'; fi # [f]: not the pgrep's own command line

# Falkon's [SpeedDial] pages: url:"…"|title:"…"; each, in QSettings' quotes; titles HTML-escaped.
pages=$(awk '/^\[/ { s = ($0 == "[SpeedDial]") } s && sub(/^pages=/, "")' "$P/settings.ini")
top=$(jq -c '.top // []' "$P/extensions/startpage.json" 2>/dev/null || echo '[]')
json=$(printf '%s' "$pages" | jq -Rs --argjson top "$top" '
    sub("^\""; "") | sub("\"\n?$"; "") | gsub("\\\\\""; "\"") | gsub("\\\\\\\\"; "\\")
    | split("\";") | map(select(contains("\"|title:\"")) | split("\"|title:\"")
        | {url: (.[0] | sub("^url:\""; "")),
           title: (.[1] | gsub("&lt;"; "<") | gsub("&gt;"; ">") | gsub("&quot;"; "\"") | gsub("&#39;"; "'"'"'") | gsub("&amp;"; "&"))})
    | {dials: ., top: $top}')
n=$(printf '%s' "$json" | jq '.dials | length')
[ "$n" -gt 0 ] || { echo "no dials in $P/settings.ini" >&2; exit 1; }

# Fuyō saves its own list as it quits: it must not run.
if ssh "$1" "pgrep -f '$app' >/dev/null"; then echo "close Fuyō on $1 first" >&2; exit 1; fi
printf '%s\n' "$json" | ssh "$1" "mkdir -p ~/$D && { [ ! -e ~/$D/startpage.json ] || cp ~/$D/startpage.json ~/$D/startpage.json.bak; } && cat > ~/$D/startpage.json"
echo "$n dials on $1 (~/$D/startpage.json)"
