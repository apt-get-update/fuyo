#!/bin/sh
# dev.sh [URL] [SHOT_AT QUIT_AT]: Fuyō from ~/fuyo-dev on the phone (build.sh PHONE puts it
# there), outside Sailjail, with its own data in ~/fuyo-dev/home; its log in ~/fuyo-dev/fuyo.log.
# With SHOT_AT: a picture of the window at /tmp/fuyo-shot.png after SHOT_AT s, and the app
# quits after QUIT_AT s.
D=$HOME/fuyo-dev W=$D/root
pkill -f "$D/fuyo" 2>/dev/null && sleep 1
dbus-send --system --type=method_call --dest=com.nokia.mce /com/nokia/mce/request com.nokia.mce.request.req_display_state_on
if [ ! -e /usr/lib64/libQt6WebEngineQuick.so.6 ]; then # QtWebEngine not installed: build.sh's copy
    export LD_LIBRARY_PATH=$W/usr/lib64 QML_IMPORT_PATH=$W/usr/lib64/qt6/qml \
        QTWEBENGINEPROCESS_PATH=$W/usr/lib64/qt6/libexec/QtWebEngineProcess \
        QTWEBENGINE_RESOURCES_PATH=$W/usr/share/qt6/resources \
        QTWEBENGINE_LOCALES_PATH=$W/usr/share/qt6/translations/qtwebengine_locales
fi
# Keel modules not installed on the phone yet (build.sh PHONE puts them in imports/).
[ -d $D/imports ] && export QML_IMPORT_PATH=$D/imports${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}
. /etc/locale.conf 2>/dev/null; export LANG
# Its own data and cache, apart from the installed app's (tests never touch the user's).
export XDG_DATA_HOME=$D/home/data XDG_CACHE_HOME=$D/home/cache
export KEEL_SAILFISHAPP_DATADIR=$D # its own translations/, not the installed app's
export QT_FORCE_STDERR_LOGGING=1 FUYO_QML=$D/qml FUYO_URL=$1 FUYO_BUS=dragon.fuyo.dev
[ -n "$PERF" ] && export FUYO_PERF=1 # PERF=1 dev.sh ...: the slow frames logged
[ -n "$2" ] && export FUYO_SHOT=/tmp/fuyo-shot.png FUYO_SHOT_AT=$2 FUYO_QUIT_AT=$3 && rm -f /tmp/fuyo-shot.png
cd $D && setsid $D/fuyo >$D/fuyo.log 2>&1 </dev/null &
[ -n "$3" ] && sleep $(($3 + 1))
grep -vE "libGLES_mali|mapper.mediatek|namespace|^\[[0-9]|EGLDisplay|libselinux|mali_kbase|swap buffers|GPU vendor|^$" $D/fuyo.log | head -40
exit 0
