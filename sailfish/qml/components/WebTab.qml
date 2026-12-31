import QtQuick 6.4
import QtWebEngine
import Sailfish.Silica 1.0
import Fuyo 1.0

// One tab's page. Shown: Active; hidden: the engine's recommendedState, Frozen at once, and
// Discarded (the renderer goes, the page reloads when shown again) only after 5 min out of
// sight, or once 3 others were shown since (BrowserPage), so a quick tab switch never reloads.
WebEngineView {
    id: web

    property int index
    property string first // the URL it opens with ("" for the Speed Dial)
    property bool started
    readonly property bool shown: index === app.current
    // On screen: the current tab while Fuyō is in front (or under the share window). Out of sight, Chromium stops drawing,
    // and the engine's recommendedState freezes the page unless it plays sound (music goes
    // on); the current tab is never discarded (no reload on return).
    readonly property bool seen: shown && (Qt.application.state === Qt.ApplicationActive || app.sharing)
    signal scrolled(real dy)
    signal menuFor(var request)
    signal dialog(var request)
    signal external(var url) // a link for another app (tel:...)
    signal permission(var request)
    signal certificate(var error)
    signal pick(var request)      // a file to upload (the native pickers, BrowserPage)
    signal pickColor(var request) // a colour field
    signal found(int active, int count) // find in page
    signal selected(int commands) // text chosen by touch, or a field held: TouchSelectionMenuRequest's flags
    onFindTextFinished: function (result) { found(result.activeMatch, result.numberOfMatches) }
    property var searchLinks: [] // the page's own search engines (OpenSearch), [{url, title}]

    // The site's own settings (Falkon's site settings), read again as each page starts; what
    // they leave at default follows Fuyō's settings.
    property string siteUrl: first
    readonly property var site: store.settings && store.siteAttributes(siteUrl) // qmllint disable unqualified
    // What a site is allowed more than others: once its page is there, not while the last one still is.
    readonly property var here: store.settings && store.siteAttributes(url.toString()) // qmllint disable unqualified
    onNavigationRequested: function (request) {
        // Another app's (tel:): the engine passes it here after a touch only; the user is asked (Falkon's WebPage).
        if (store.external(request.url)) { // qmllint disable unqualified
            request.reject()
            if (request.isMainFrame) external(request.url)
            return
        }
        if (request.isMainFrame) siteUrl = request.url.toString()
        // A link to a user script (Falkon's GM_Plugin::acceptNavigationRequest()): it is shown,
        // and GreaseMonkey asks to install it.
        if (request.isMainFrame && request.navigationType === WebEngineNavigationRequest.LinkClickedNavigation
                && /\.user\.js$/.test(request.url.toString().replace(/[?#].*$/, "")))
            store.greasemonkey.downloadScript(request.url) // qmllint disable unqualified
    }
    onPermissionRequested: function (request) { if (!store.decidePermission(request)) permission(request) } // qmllint disable unqualified

    // A tab opened behind is drawn under the current one (and kept awake) until its first
    // picture is taken, so the tabs page shows it too.
    property bool _fresh: true
    readonly property bool _behind: started && _fresh && !seen
    Timer { running: web._behind; interval: 20000; onTriggered: web._fresh = false } // a page that never ends loading
    // An empty tab draws nothing: its Speed Dial shows, on the ambience's glass.
    visible: (seen || _behind) && first !== ""
    z: seen ? 1 : 0
    // CSS width 412 px whichever way the phone faces, as an Android phone: Keel gives Qt a
    // pixel ratio of 1, so the page is zoomed instead; times the system's text size (Settings >
    // Display > Text size: Silica's font sizes over their base ones).
    readonly property real natural: Math.min(Screen.width, Screen.height) / 412
                                    * (Theme.fontSizeMediumBase > 0 ? Theme.fontSizeMedium / Theme.fontSizeMediumBase : 1)
    // Over 5 the engine changes nothing at all.
    zoomFactor: Math.min(5, natural * (site.zoom || store.settings.zoom) / 100) // qmllint disable unqualified
    lifecycleState: seen || _behind ? WebEngineView.LifecycleState.Active
                  : recommendedState === WebEngineView.LifecycleState.Discarded && (shown || !_resting) ? WebEngineView.LifecycleState.Frozen
                  : recommendedState
    property bool _resting // 5 min out of sight, or rest()
    property real leftAt // when it was last seen, 0: never
    function rest() { _resting = true }
    Timer { id: resting; interval: 5 * 60 * 1000; onTriggered: web.rest() }
    on_BehindChanged: if (!_behind && !seen) resting.restart() // opened behind, not looked at yet
    onSeenChanged: {
        _resting = false
        if (seen) resting.stop(); else { leftAt = Date.now(); resting.restart() }
        if (seen && _dead) revive() // a renderer lost while out of sight (below)
    }
    // Under the page: dark until it draws (no white flash), then white, as a page that sets no
    // colours of its own writes in black. A dark page paints its own.
    property bool _drawn
    backgroundColor: app.dark && !_drawn ? "black" : "white"
    onLoadProgressChanged: if (loadProgress > 0) _drawn = loadProgress >= 50 // 0: still the page before
    settings.dnsPrefetchEnabled: true
    settings.webRTCPublicInterfacesOnly: true // as Falkon: no local addresses to the sites
    // A file:// page (a download opened from its notification) reads no other local file.
    settings.localContentCanAccessFileUrls: false
    // Falkon's AutoFill hears the page's login forms on this channel, in the application's world.
    webChannel: store.webChannel // qmllint disable unqualified
    webChannelWorld: WebEngineScript.ApplicationWorld
    settings.autoLoadImages: site.autoLoadImages
    settings.javascriptEnabled: site.javascriptEnabled
    settings.javascriptCanOpenWindows: here.javascriptCanOpenWindows
    settings.javascriptCanAccessClipboard: here.javascriptCanAccessClipboard
    settings.javascriptCanPaste: here.javascriptCanPaste
    settings.allowWindowActivationFromJavaScript: here.allowWindowActivationFromJavaScript
    settings.localStorageEnabled: site.localStorageEnabled
    settings.fullScreenSupportEnabled: site.fullScreenSupportEnabled
    settings.allowRunningInsecureContent: here.allowRunningInsecureContent
    settings.playbackRequiresUserGesture: site.playbackRequiresUserGesture
    settings.readingFromCanvasEnabled: site.readingFromCanvasEnabled
    settings.forceDarkMode: site.forceDarkMode

    function start() {
        if (started) return
        started = true
        if (first !== "") url = first
    }
    Component.onCompleted: start()
    // Closed: its page ends here and now. Else the page's answer to a script (its colour, a video playing)
    // can come once the view has lost its QML engine, which QQuickWebEngineView::runJavaScript() does not check: a crash.
    Component.onDestruction: {
        visible = false // the engine discards a hidden page only
        lifecycleState = WebEngineView.LifecycleState.Discarded
    }

    // Reader mode (the page's menu): the article alone, in the phone's font and colours, in the
    // page's place (data/reader.js); the page behind stays as it is.
    property bool reading
    property string _read // the address read
    function read(on) {
        if (!on) {
            reading = false
            runJavaScript("window.fuyoReader && fuyoReader.leave()", WebEngineScript.ApplicationWorld)
            return
        }
        var scheme = app.dark ? Theme.LightOnDark : Theme.DarkOnLight
        var link = Theme.highlightFromColor(app.siteColor.a > 0 ? app.siteColor : Theme.highlightColor, scheme)
        var look = { font: Theme.fontFamily, background: app.dark ? "#121212" : "#f7f5f0", colour: app.dark ? "#e0e0e0" : "#1c1c1c", link: link.toString() }
        _read = _page(url)
        runJavaScript(store.readerScript() + "fuyoReader.enter(" + JSON.stringify(look) + ")", WebEngineScript.ApplicationWorld, function (ok) { // qmllint disable unqualified
            web.reading = ok === true && web._read === web._page(web.url)
            if (ok !== true) app.notice(qsTr("No article found on this page"))
        })
    }
    function _page(u) { return u.toString().replace(/#.*$/, "") }

    onUrlChanged: {
        started = true
        if (reading && _page(url) !== _read) read(false) // the page moved on by itself
        if (index < app.tabs.count) app.tabs.setProperty(index, "url", url.toString())
        // Another site: its colour at once (the one it had last, else its icon's, fetched now),
        // until its own icon or theme-color comes.
        var h = store.host(url).replace(/^www\./, "") // qmllint disable unqualified
        if (h === _host) return
        _host = h
        _fav = store.siteColour(h) // qmllint disable unqualified
        _meta = ""
        _own = false
        paint()
        store.fetchSiteColour(url.toString()) // qmllint disable unqualified
    }
    Connections {
        target: store // qmllint disable unqualified
        function onSiteColourFound(host, colour) { if (host === web._host && !web._own) { web._fav = colour; web.paint() } }
    }
    onTitleChanged: if (index < app.tabs.count) app.tabs.setProperty(index, "title", title)
    // Its icon for the tabs page (a hidden page drops it again once in).
    onIconChanged: if (index < app.tabs.count && icon.toString() !== "") app.tabs.setProperty(index, "icon", icon.toString())

    onLoadingChanged: function (r) {
        if (r.status === WebEngineView.LoadSucceededStatus) reading = false // a new page, or this one again
        if (r.status !== WebEngineView.LoadStartedStatus) _drawn = true
        if (r.status === WebEngineView.LoadFailedStatus) _fresh = false
        if (r.status === WebEngineView.LoadFailedStatus || r.status === WebEngineView.LoadStoppedStatus) siteUrl = url.toString() // it stays here
        if (r.status !== WebEngineView.LoadSucceededStatus) return
        if (shown) scrolled(-1e6) // a new page starts at its top: the bar shows (a short page never scrolls)
        store.visit(url.toString(), title) // qmllint disable unqualified
        // A saved login for this site: Falkon's AutoFill fills the form.
        var fill = store.fillScript(url.toString()) // qmllint disable unqualified
        if (fill !== "") runJavaScript(fill, WebEngineScript.ApplicationWorld)
        // AdBlock's element hiding, as Falkon: once loaded, out of the page's own scripts' reach.
        adblock.scripts(url).forEach(function (js) { web.runJavaScript(js, WebEngineScript.ApplicationWorld) }) // qmllint disable unqualified
        // The site's colour, after the favicon's: its <meta name="theme-color">, the first
        // that fits the scheme.
        runJavaScript("(function () { var dark = matchMedia('(prefers-color-scheme: dark)').matches;"
                      + " var all = document.querySelectorAll('meta[name=\"theme-color\"]');"
                      + " for (var i = 0; i < all.length; i++) { var m = all[i].media;"
                      + "   if (!m || matchMedia(m).matches) return all[i].content; } return ''; })()",
                      function (c) { web._meta = c || ""; if (c) web._own = true; web.paint() })
        // Falkon's Scripts::getOpenSearchLinks(): the page's search engines, for the menu.
        runJavaScript("(function () { var out = []; var links = document.getElementsByTagName('link');"
                      + " for (var i = 0; i < links.length; ++i) { var e = links[i];"
                      + "   if (e.type == 'application/opensearchdescription+xml') out.push({ url: e.href, title: e.title }); }"
                      + " return out; })()", WebEngineScript.ApplicationWorld, function (links) { web.searchLinks = links || [] })
        tabShot.restart()
        keepIcon()
    }

    // The site's colour, as the desktop's Tint: the favicon's most present vivid hue, else
    // the page's theme-color; that hue at saturation 75 % at most, lightness 38 %. A grey
    // (white, black) gives none, as Ryūgin drops its grey covers.
    property string _fav
    property string _meta
    property string _host // the site's, for its kept colour
    property bool _own    // its own icon came: the kept or fetched colour gives way
    function paint() {
        var c = _fav || _meta
        if (c !== "" && _own) store.keepSiteColour(_host, c) // qmllint disable unqualified
        if (c !== "") {
            c = Qt.lighter(c, 1.0)
            c = c.hslSaturation < 0.12 ? "" : Qt.hsla(Math.max(c.hslHue, 0), Math.min(c.hslSaturation, 0.75), 0.38, 1)
        }
        if (index < app.tabs.count) app.tabs.setProperty(index, "color", c === "" ? "" : c.toString())
    }
    Image {
        visible: false
        width: 16; height: 16
        sourceSize: Qt.size(16, 16)
        source: web.icon
        onStatusChanged: if (status === Image.Ready) grabToImage(function (r) {
            var c = store.dominant(r.image) // qmllint disable unqualified
            web._own = true
            web._fav = c
            web.paint()
        })
    }

    // A Speed Dial page: its icon kept for its tile (Store::saveThumb()), the engine giving
    // icons only for pages open.
    Image {
        id: dialIcon
        visible: false
        width: 64; height: 64
        sourceSize: Qt.size(64, 64)
        source: web.icon
        onStatusChanged: if (status === Image.Ready) web.keepIcon()
    }
    // Its dial, if any: the same address but for the scheme, "www." or a "/" at the end.
    function dialOf(u) {
        var key = function (a) { return a.replace(/^\w+:\/\/(www\.)?/, "").replace(/\/$/, "") }
        var k = key(u)
        var d = store.dialUrls.find(function (x) { return key(x) === k }) // qmllint disable unqualified
        return d || ""
    }
    function keepIcon() {
        var u = dialOf(url.toString())
        if (dialIcon.status !== Image.Ready || u === "") return
        var tmp = store.dataDir + "/thumbs/new-" + index + ".png" // qmllint disable unqualified
        dialIcon.grabToImage(function (r) { if (r.saveToFile(tmp)) store.saveThumb(u, tmp) }) // qmllint disable unqualified
    }

    property real _lastY: 0
    onScrollPositionChanged: {
        var dy = scrollPosition.y - _lastY
        _lastY = scrollPosition.y
        if (shown) scrolled(scrollPosition.y <= 0 ? -1e6 : dy)
    }

    onNewWindowRequested: function (request) {
        if (adblock.popupBlocked(web.url, request.requestedUrl)) return // a $popup rule (Falkon's AdBlockPlugin) // qmllint disable unqualified
        var i = app.openTab("", request.destination === WebEngineNewWindowRequest.InNewBackgroundTab)
        var v = app.browser.view(i)
        if (v) request.openIn(v)
    }
    onContextMenuRequested: function (request) {
        request.accepted = true
        if (request.linkUrl.toString() !== "" || request.mediaUrl.toString() !== "") menuFor(request)
    }
    // Text chosen: the browser's own bar (SelectionBar) in place of the engine's small box, and
    // Sailfish's handles. The engine does not say which handle is which: the first in the text is
    // the start; one alone is the caret's, its point up. The engine's own hold area is 24 px: a
    // TouchGrip as large as a finger needs passes the touch on to it.
    onTouchSelectionMenuRequested: function (request) {
        request.accepted = true
        selected(request.touchSelectionCommandFlags)
    }
    property var _handles: []
    touchHandleDelegate: Component {
        Item {
            id: handle
            readonly property Item other: web._handles.find(function (h) { return h !== handle && h.visible }) || null
            readonly property bool start: other !== null && (Math.abs(y - other.y) > height / 2 ? y < other.y : x < other.x)
            Component.onCompleted: web._handles = web._handles.concat([handle])
            Component.onDestruction: if (web) web._handles = web._handles.filter(function (h) { return h !== handle })
            Image {
                x: handle.other === null ? handle.width / 2 : handle.start ? handle.width - width : 0
                width: Theme.iconSizeSmall
                height: width
                rotation: handle.other === null ? 45 : 0
                transformOrigin: Item.TopLeft
                source: "image://theme/icon-m-textselection-" + (handle.start ? "start" : "end")
            }
            TouchGrip { // from the handle's point outwards, never over the text chosen
                target: handle
                x: handle.other === null ? (handle.width - width) / 2 : handle.start ? handle.width - width : 0
                width: Theme.itemSizeSmall
                height: width
            }
        }
    }
    onJavaScriptDialogRequested: function (request) {
        request.accepted = true
        dialog(request)
    }
    onFileDialogRequested: function (request) {
        request.accepted = true
        pick(request)
    }
    onColorDialogRequested: function (request) {
        request.accepted = true
        pickColor(request)
    }
    // A video plays, with its sound or in full screen (another site's, in a frame: in full screen
    // only): BrowserPage keeps the screen on. Asked while there is sound, then until it ends.
    property bool watched
    Timer {
        interval: 5000
        repeat: true
        triggeredOnStart: true
        running: web.seen && (web.recentlyAudible || web.isFullScreen || web.watched)
        onRunningChanged: if (!running) web.watched = false
        onTriggered: web.runJavaScript("(function () { var full = document.fullscreenElement; return full instanceof HTMLIFrameElement"
                                       + " || Array.prototype.some.call(document.querySelectorAll('video'), function (v) {"
                                       + " return !v.paused && !v.ended && v.videoWidth > 0 && (!!full || !v.muted) }) })()",
                                       WebEngineScript.ApplicationWorld, function (r) { web.watched = web.seen && r === true })
    }
    onFullScreenRequested: function (request) { // isFullScreen follows (BrowserPage)
        request.accept()
        if (request.toggleOn) app.notice(qsTr("%1 is in full screen").arg(store.host(request.origin, true))) // qmllint disable unqualified
    }
    // A renderer gone (out of memory, a crash): the page loads again when it is on screen;
    // a second loss within a minute stays, with a notice (no reload loop).
    property bool _dead
    property double _revived
    onRenderProcessTerminated: function (status, code) {
        if (status === WebEngineView.NormalTerminationStatus) return
        console.warn("renderer died:", index, status, code)
        _dead = true
        if (seen) revive()
    }
    function revive() {
        _dead = false
        if (Date.now() - _revived < 60000) { app.notice(qsTr("This page stopped"), true); return }
        _revived = Date.now()
        Qt.callLater(reload)
    }

    // A certificate the engine refuses: one allowed before for this site goes on, else the page
    // asks (Falkon's NetworkManager::certificateError(); the exception is by certificate too).
    onCertificateError: function (error) {
        if (!error.isMainFrame) { error.rejectCertificate(); return } // a piece of the page: refused, no question
        if (error.overridable && store.sslAccepted(error)) { error.acceptCertificate(); return } // qmllint disable unqualified
        error.defer()
        certificate(error)
    }

    // The tab's picture (the tabs page, the cover): taken a moment after each page loads while
    // it is on screen, and when the tabs page opens; kept on disk (Store::tabThumb()), so the
    // next start shows it too. (A grab's own in-memory URL is not found by the tabs page's
    // Image: "Protocol itemgrabber is unknown".) The time in the URL makes it read anew.
    function picture() {
        var u = url.toString()
        if (u === "") return
        grabToImage(function (r) {
            web._fresh = false
            var f = store.tabThumb(u, true) // qmllint disable unqualified
            if (r.saveToFile(f) && web.index < app.tabs.count)
                app.tabs.setProperty(web.index, "thumb", "file://" + f + "?" + Date.now())
        }, Qt.size(width / 2, height / 2))
    }
    Timer {
        id: tabShot
        interval: 1500
        // Only while the browser page is in front (not under the tabs page): else a black picture.
        onTriggered: if ((web.seen || web._behind) && !web.loading && pageStack.currentPage === app.browser) web.picture()
    }
}
