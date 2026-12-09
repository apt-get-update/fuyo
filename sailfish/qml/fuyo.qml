import QtQuick 6.4
import Sailfish.Silica 1.0
import Nemo.Notifications 1.0
import QtWebEngine
import "pages"

// 扶揺 Fuyō: the tabs (a model the pages share), the site's colour over every page (its
// trademark, as Ryūgin's cover colours), the cover, the keyboard's link.
ApplicationWindow {
    id: app

    // url, title, color (the page's theme-color, "" for none), thumb (a picture of the page),
    // icon (its favicon), lazy (a restored tab: it loads when first shown, as Falkon's "load tabs on activation").
    property ListModel tabs: ListModel {}
    property var closed: [] // the last closed tabs' URLs, newest last (Falkon's ClosedTabsManager)
    property int current: 0
    readonly property var tab: current >= 0 && current < tabs.count ? tabs.get(current) : null
    property Item browser // BrowserPage, once made
    // The system's share window is open over Fuyō: the page stays drawn behind it (WebTab.seen),
    // until Fuyō is in front again.
    property bool sharing

    // The site's colour (WebTab: the favicon's, else the page's theme-color), else the
    // ambience's highlight; off in the settings: the ambience's.
    readonly property color siteColor: store.settings.tint && tab && tab.color !== "" ? tab.color : "transparent" // qmllint disable unqualified
    readonly property color _target: siteColor.a > 0 ? Theme.highlightFromColor(siteColor, Theme.colorScheme) : Theme.highlightColor
    // A new colour fades over 800 ms along the hue, never through an RGB mix (it passes by
    // grey), as Ryūgin's: a near hue walks the short way round; a far one (over 120°) fades
    // out to grey, turns there unseen, and fades back in.
    readonly property color tint: Qt.hsla(_h, _s * _ink, _l, 1)
    property real _fh; property real _fs; property real _fl
    property real _th; property real _ts; property real _tl
    property real _t: 1
    NumberAnimation { id: fade; target: app; property: "_t"; from: 0; to: 1; duration: 800 }
    function _ease(x) { return x * x * (3 - 2 * x) }
    readonly property real _dh: { var d = _th - _fh; return d > 0.5 ? d - 1 : d < -0.5 ? d + 1 : d }
    readonly property bool _far: Math.abs(_dh) > 1 / 3
    readonly property real _h: { var v = _far ? (_t < 0.5 ? _fh : _th) : _fh + _dh * _ease(_t); return v - Math.floor(v) }
    readonly property real _s: _fs + (_ts - _fs) * _ease(_t)
    readonly property real _l: _fl + (_tl - _fl) * _ease(_t)
    readonly property real _ink: _far ? _ease(Math.abs(1 - 2 * _t)) : 1
    function _toward(jump) {
        _fh = jump ? _target.hslHue : _h; _fs = jump ? _target.hslSaturation : _s; _fl = jump ? _target.hslLightness : _l
        _th = _target.hslHue >= 0 ? _target.hslHue : _fh
        _ts = Math.max(0, _target.hslSaturation)
        _tl = _target.hslLightness
        if (jump) _t = 1; else fade.restart()
    }
    on_TargetChanged: _toward(false)

    // Cookie banners (the setting): DuckDuckGo's autoconsent in every page and frame, in the
    // page's own world (its rules click the page's own buttons), as Atlantic does.
    property var _consent: null
    readonly property bool _banners: store.settings.cookieBanners // qmllint disable unqualified
    on_BannersChanged: _refuseBanners()
    function _refuseBanners() {
        var scripts = WebEngine.defaultProfile.userScripts
        if (_banners && !_consent) {
            var s = WebEngine.script()
            s.name = "autoconsent"
            s.sourceUrl = Qt.resolvedUrl("../data/autoconsent.js")
            s.injectionPoint = WebEngineScript.DocumentCreation
            s.worldId = WebEngineScript.MainWorld
            s.runsOnSubFrames = true
            scripts.insert(s)
            _consent = s
        } else if (!_banners && _consent) {
            scripts.remove(_consent)
            _consent = null
        }
    }

    // Sites asked for their desktop pages (the page menu): their scripts see the desktop too.
    property var _desktopScript: null
    readonly property var _desktopSites: store.settings.desktopSites // qmllint disable unqualified
    on_DesktopSitesChanged: _desktopPages()
    function _desktopPages() {
        var scripts = WebEngine.defaultProfile.userScripts
        if (_desktopScript) scripts.remove(_desktopScript)
        _desktopScript = null
        var source = store.desktopScript() // qmllint disable unqualified
        if (source === "") return
        var s = WebEngine.script()
        s.name = "desktop"
        s.sourceCode = source
        s.injectionPoint = WebEngineScript.DocumentCreation
        s.worldId = WebEngineScript.MainWorld
        s.runsOnSubFrames = true
        scripts.insert(s)
        _desktopScript = s
    }

    function openTab(url, background, lazy) {
        // A restored tab shows its picture from the last time (Store::tabThumb()).
        var shot = lazy && url ? store.tabThumb(url) : "" // qmllint disable unqualified
        tabs.append({ url: url || "", title: "", color: "", thumb: shot ? "file://" + shot : "", icon: "", lazy: !!lazy })
        if (!background) current = tabs.count - 1
        return tabs.count - 1
    }
    // Back to the site, from whatever page is over it (the tabs, the settings...).
    function toSite() {
        if (browser && pageStack.currentPage !== browser) pageStack.pop(browser, PageStackAction.Immediate)
    }
    function reopenTab() {
        if (closed.length === 0) return
        var list = closed.slice()
        openTab(list.pop())
        closed = list
    }
    // A new tab: its page over the current one (the site, the tabs), back returns there.
    function newTab() { pageStack.push(Qt.resolvedUrl("pages/NewTabPage.qml")) }
    function closeTab(i) {
        if (i < 0 || i >= tabs.count) return
        if (tabs.get(i).url !== "") closed = closed.concat([tabs.get(i).url]).slice(-10)
        tabs.remove(i)
        if (tabs.count === 0) openTab("")
        if (current >= tabs.count || i < current) current = Math.max(0, current - (i < current ? 1 : 0))
        if (current >= tabs.count) current = tabs.count - 1
    }

    initialPage: Component { BrowserPage {} }
    cover: Qt.resolvedUrl("cover/CoverPage.qml")
    allowedOrientations: defaultAllowedOrientations
    _defaultPageOrientations: defaultAllowedOrientations

    Component.onCompleted: {
        _toward(true)
        _refuseBanners()
        _desktopPages()
        // At start, as the settings say: the last session's tabs, or the Speed Dial; a link from
        // another app in a new tab over them.
        var last = store.session() // qmllint disable unqualified
        var list = store.settings.startup === "session" ? last.urls : [] // qmllint disable unqualified
        list.forEach(function (u) { openTab(u, true, true) })
        if (startUrl !== "" || tabs.count === 0) openTab(startUrl) // qmllint disable unqualified
        else current = Math.max(0, Math.min(last.current, tabs.count - 1))
        _restored = true
        // Falkon's web channel and form observer in every page (passwords).
        var sources = store.autofillScripts() // qmllint disable unqualified
        var names = ["_falkon_webchannel", "_falkon_autofill", "_fuyo_scroll"]
        var points = [WebEngineScript.DocumentCreation, WebEngineScript.DocumentReady, WebEngineScript.DocumentReady]
        for (var i = 0; i < sources.length; ++i) {
            var script = WebEngine.script()
            script.name = names[i]
            script.sourceCode = sources[i]
            script.injectionPoint = points[i]
            script.worldId = WebEngineScript.ApplicationWorld
            script.runsOnSubFrames = true
            WebEngine.defaultProfile.userScripts.insert(script)
        }
        var names = ["highlightColor", "secondaryHighlightColor", "highlightBackgroundColor", "highlightDimmerColor"]
        names.forEach(function (name) {
            pageStack.palette[name] = Qt.binding(function () {
                if (name === "highlightColor") return app.tint
                var f = name === "secondaryHighlightColor" ? Theme.secondaryHighlightFromColor
                      : name === "highlightBackgroundColor" ? Theme.highlightBackgroundFromColor
                      : Theme.highlightDimmerFromColor
                return f(app.tint, Theme.colorScheme)
            })
        })
    }

    // The session: the tabs' URLs (empty tabs left out, the current one counted among the
    // rest), kept a second after a tab opens, closes, moves on, or is chosen; at once when Fuyō
    // leaves the front or quits.
    property bool _restored
    property string _saved
    Connections {
        target: app.tabs
        function onCountChanged() { if (app._restored) saveSession.restart() }
        function onDataChanged(from, to, roles) { if (app._restored) saveSession.restart() }
        function onRowsMoved() { if (app._restored) saveSession.restart() }
    }
    onCurrentChanged: if (_restored) saveSession.restart()
    Connections {
        target: Qt.application
        function onStateChanged() {
            if (Qt.application.state === Qt.ApplicationActive) app.sharing = false
            else saveSession.save()
        }
        function onAboutToQuit() { saveSession.save() }
    }
    Timer {
        id: saveSession
        interval: 1000
        onTriggered: save()
        function save() {
            stop()
            if (!app._restored) return
            var urls = [], current = 0
            for (var i = 0; i < app.tabs.count; ++i) {
                if (i === app.current) current = urls.length
                if (app.tabs.get(i).url !== "") urls.push(app.tabs.get(i).url)
            }
            var key = JSON.stringify([urls, current])
            if (key === app._saved) return // a title or colour changed, not the session
            app._saved = key
            store.saveSession(urls, current) // qmllint disable unqualified
        }
    }

    // The keyboard's link (keyboard.h): which way the pages face, and the app in front.
    readonly property int _angle: {
        var o = pageStack.currentPage ? pageStack.currentPage.orientation : Orientation.Portrait
        return o === Orientation.Landscape ? 90 : o === Orientation.PortraitInverted ? 180
             : o === Orientation.LandscapeInverted ? 270 : 0
    }
    readonly property bool _front: Qt.application.state === Qt.ApplicationActive
    on_AngleChanged: keyboard.set(_angle, _front) // qmllint disable unqualified
    on_FrontChanged: keyboard.set(_angle, _front) // qmllint disable unqualified

    // The keyboard closed (a swipe down) takes the field's focus with it, as Silica's fields do
    // under Qt 5 (Keel's kept it): the next tap on the field opens it again (as Ryūgin).
    Connections {
        target: Qt.inputMethod
        function onVisibleChanged() {
            var item = app.Window.activeFocusItem
            while (!Qt.inputMethod.visible && item && item.focusOutBehavior === undefined) item = item.parent
            if (!Qt.inputMethod.visible && item) item.focus = false
        }
    }

    // A link from another app (over D-Bus, Store::openUrl): a tab, Fuyō to the front.
    Connections {
        target: store // qmllint disable unqualified
        function onOpenRequested(url) {
            if (url !== "") openTab(url)
            app.toSite()
            activate()
        }
    }

    // A download: a notification as it starts, the same one when done; a tap opens the file.
    Connections {
        target: store // qmllint disable unqualified
        function onDownloadStarted(name) {
            done.summary = name
            done.body = qsTr("Downloading")
            done.file = ""
            done.publish()
        }
        function onDownloadFinished(name, path, ok) {
            done.summary = name
            done.body = ok ? qsTr("Saved in Downloads") : qsTr("Download failed")
            done.file = path
            done.publish()
        }
    }
    Notification {
        id: done
        property string file
        appName: "Fuyō"
        icon: "icon-lock-information"
        isTransient: true
        onClicked: if (file !== "") Qt.openUrlExternally("file://" + file)
    }

    // A site's notification (its permission granted): a Sailfish one; a tap shows the page.
    Connections {
        target: WebEngine.defaultProfile
        function onPresentNotification(n) { webNote.createObject(app, { source: n }).publish() }
    }
    Component {
        id: webNote
        Notification {
            property var source
            appName: "Fuyō"
            summary: source.title
            body: source.message
            isTransient: true
            Component.onCompleted: source.show()
            onClicked: { source.click(); app.activate(); destroy() }
            onClosed: { source.close(); destroy() }
        }
    }

    // FUYO_PERF: the frames that took long (over 20 ms) logged ("perf:"), a sum every 10 s
    // (after Ryūgin's).
    FrameAnimation {
        running: perf // qmllint disable unqualified
        property int frames
        property int slow
        property real worst
        property real total
        onTriggered: {
            frames++
            total += frameTime
            worst = Math.max(worst, frameTime)
            if (frameTime > 0.02) { slow++; console.log("perf: slow", Math.round(frameTime * 1000), "ms") }
            if (total < 10) return
            console.log("perf: frames", frames, "slow", slow, "worst", Math.round(worst * 1000), "ms", "fps", Math.round(frames / total))
            frames = slow = 0
            worst = total = 0
        }
    }
}
