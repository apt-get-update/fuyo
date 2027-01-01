import QtQuick 6.4
import QtWebEngine
import Sailfish.Silica 1.0
import Sailfish.Share 1.0
import Nemo.KeepAlive 1.2
import "../components"

// The page: the tabs' web views, the Speed Dial on an empty tab, and the bar at the foot
// (after the Sailfish Browser's). A swipe along the bar goes back (right) or forward (left).
// The bar hides as the page scrolls down.
Page {
    id: page

    // The shown tab's own state: a full-screen video in a tab closed or left does not keep the bar away.
    readonly property bool fullScreen: page.web !== null && page.web.isFullScreen
    property bool barShown: true
    readonly property var web: views.count > app.current ? view(app.current) : null
    readonly property bool empty: !app.tab || app.tab.url === ""
    // Hide the notch (the setting, as nephros' "Paint the Top Notch Black"): in portrait, the
    // page starts under a black band over the camera's cutout.
    readonly property real notch: store.settings.notch && Screen.topCutout.height > 0 && page.orientation === Orientation.Portrait // qmllint disable unqualified
                                  ? Screen.topCutout.height + 2 : 0

    // The keyboard's height, at once. It comes over the page, which keeps its size (fuyo.qml).
    readonly property real keyboard: !Qt.inputMethod.visible ? 0
                                     : isPortrait ? Qt.inputMethod.keyboardRectangle.height : Qt.inputMethod.keyboardRectangle.width

    // The screen stays on while a video plays in the tab shown.
    DisplayBlanking { preventBlanking: page.status === PageStatus.Active && page.web !== null && page.web.watched }

    function view(i) { // null: a restored tab not shown yet
        var slot = views.itemAt(i)
        return slot ? slot.item : null
    }
    // The 3 tabs seen last stay loaded; those before them give their memory back (Falkon's
    // WebTab::unload(), by itself). One opened behind waits for its first look, 5 min.
    function restOthers() {
        var left = []
        for (let i = 0; i < views.count; ++i) {
            let v = view(i)
            if (v && !v.shown && v.leftAt > 0) left.push(v)
        }
        left.sort(function (a, b) { return b.leftAt - a.leftAt }).slice(3).forEach(function (v) { v.rest() })
    }
    // The page scrolled (its own scroll, or a box's: a manga reader's): down hides the bar, up
    // (or back at the top) shows it.
    function scrolled(dy) {
        if (dy < -12) barShown = true
        else if (dy > 12) barShown = false
    }
    Connections { target: store; function onPageScrolled(dy) { page.scrolled(dy) } } // qmllint disable unqualified
    function load(text, newTab) {
        var u = store.urlFor(text) // qmllint disable unqualified
        entry.close()
        if (u === "") return
        if (newTab || !page.web) app.openTab(u)
        else if (page.empty) { app.tabs.setProperty(app.current, "url", u); page.web.url = u }
        else page.web.url = u
        barShown = true
    }
    function openAddress(newTab) { entry.open(page.empty ? "" : page.web.url.toString(), newTab) }
    // A long press on a dial: out of its folder, or removed (a remorse first); on the sheet and
    // remorse given (NewTabPage's), else this page's.
    function dialMenu(url, name, folder, onSheet, onRemorse) {
        var sh = onSheet || sheet, rm = onRemorse || remorse
        var rows = []
        if (folder !== "") rows.push({ icon: "image://theme/icon-m-back", text: qsTr("Out of %1").arg(folder),
                                       action: function () { store.leaveFolder(url) } }) // qmllint disable unqualified
        rows.push({ icon: "image://theme/icon-m-remove", text: qsTr("Remove from Speed Dial"), action: function () {
            rm.execute(qsTr("Removing %1").arg(name), function () { store.removeDial(url) }) // qmllint disable unqualified
        } })
        sh.open(name, rows)
    }
    function showTabs() { pageStack.push(Qt.resolvedUrl("TabsPage.qml")) }

    allowedOrientations: Orientation.All
    showNavigationIndicator: false
    // A swipe across the page belongs to the site (no tabs attached to the right: tried, the
    // sites' own swipes took it); Silica's back is the bar's.
    backNavigation: false
    Component.onCompleted: app.browser = page
    // Turned either way: the bar shows, then hides as the page scrolls down, as ever.
    onIsLandscapeChanged: barShown = true

    // The page under the bar and the sheet: their glass blurs it.
    Item {
        id: content
        // The site is laid out again only for a field of its own: the address and find in page
        // come over it.
        y: page.notch
        width: parent.width
        height: page.height - y - (page.empty || page.web && page.web.activeFocus ? page.keyboard : 0)

        Repeater {
            id: views
            model: app.tabs
            // A tab's page is made when it is first shown (a tab opened behind: at once): each one
            // holds screen-size pictures, some 30 MB, even with nothing in it.
            Loader {
                id: slot
                readonly property bool shown: model.index === app.current
                anchors.fill: parent
                z: item ? item.z : 0
                active: !model.lazy
                onShownChanged: if (shown) active = true
                Component.onCompleted: if (shown) active = true
                sourceComponent: WebTab {
                    index: model.index
                    first: model.url
                    onSeenChanged: Qt.callLater(page.restOthers)
                    onScrolled: function (dy) { page.scrolled(dy) }
                    onMenuFor: function (r) { page.linkMenu(r) }
                    onDialog: function (r) { page.jsDialog(r, this) }
                    onExternal: function (url) { page.askExternal(url, this) }
                    onPermission: function (r) { page.askPermission(r, this) }
                    onCertificate: function (e) { page.askCertificate(e, this) }
                    onPick: function (r) { page.pickFiles(r) }
                    onPickColor: function (r) { page.pickColor(r) }
                    onSelected: function (commands) { if (shown && commands) selection.open(this, commands) }
                    onFound: function (active, count) { if (index === app.current) page.findCount = count > 0 ? active + "/" + count : "0" }
                }
            }
        }

        // An empty tab: the Speed Dial.
        SilicaFlickable {
            anchors.fill: parent
            anchors.bottomMargin: bar.height
            visible: page.empty
            contentHeight: dials.y + dials.height + Theme.paddingLarge
            SpeedDial {
                id: dials
                y: Theme.paddingLarge
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                onOpen: function (url) { page.load(url) }
                onHold: function (url, name, folder) { page.dialMenu(url, name, folder) }
            }
            VerticalScrollDecorator {}
        }

        // Text chosen: a touch on the page (seen, never taken) puts its bar away, as the engine
        // does its own; it asks for it again when the finger leaves and the text is still chosen.
        Item {
            anchors.fill: parent
            z: 2
            visible: selection.opened
            PointHandler { onActiveChanged: if (active) selection.close() }
        }
    }

    // The bar, after the Sailfish Browser's, on glass tinted with the site's colour (through
    // the palette): tabs (their count; the icon turns as one opens or closes) · back (folds away
    // with nowhere to go; stays, dimmed, while forward shows: else the padlock would slide under the
    // finger that went back) · the padlock (red on plain http; the connection) · the address (a long
    // press copies it) · stop (while loading, else folded) · forward (folds as back) · menu.
    Item {
        id: bar

        readonly property color ink: Theme.primaryColor
        readonly property string url: page.web && !page.empty ? page.web.url.toString() : ""
        width: parent.width
        height: Theme.itemSizeMedium
        // Shown while a page loads (a tapped link gives a sign), else it hides as the page
        // scrolls down; off the screen it is not drawn (nor its glass's blur). The keyboard comes over
        // it. Only its own rise is animated, not the page's turn.
        property real lift: (page.barShown || (page.web && page.web.loading)) && !page.fullScreen ? height : 0
        y: page.height - lift
        visible: lift > 0
        Behavior on lift { NumberAnimation { duration: 180; easing.type: Easing.InOutQuad } }
        Glass { source: content }

        // The button under the finger, lit while pressed (as Jolla's IconButton).
        Rectangle {
            visible: tap.lit !== null
            x: tap.lit ? buttons.x + tap.lit.x : 0
            width: tap.lit ? tap.lit.width : 0
            height: parent.height
            color: Theme.rgba(page.palette.highlightBackgroundColor, Theme.highlightBackgroundOpacity)
        }

        // Load progress: a hairline along the bar's top.
        Rectangle {
            height: Math.round(Theme.pixelRatio * 2)
            width: page.web && page.web.loading ? parent.width * page.web.loadProgress / 100 : 0
            visible: width > 0
            color: page.palette.highlightColor
        }

        // In landscape, clear of the camera's notch (as Ryūgin's bar).
        Row {
            id: buttons
            // Back, forward and stop: as wide as Jolla's, so the address keeps its room.
            readonly property real middle: Theme.iconSizeMedium + 2 * (page.isLandscape ? Theme.paddingMedium : Theme.paddingSmall)
            anchors {
                fill: parent
                leftMargin: page.orientation === Orientation.Landscape ? Screen.topCutout.height : 0
                rightMargin: page.orientation === Orientation.LandscapeInverted ? Screen.topCutout.height : 0
            }
            Item {
                id: tabsButton
                width: Theme.itemSizeMedium; height: parent.height
                Icon {
                    id: tabsIcon
                    anchors.centerIn: parent
                    source: "image://theme/icon-m-tabs"
                    color: bar.ink
                    RotationAnimator on rotation { id: turn; duration: 1500; alwaysRunToEnd: true; running: false }
                }
                Label {
                    anchors.centerIn: parent
                    text: app.tabs.count
                    font.pixelSize: Theme.fontSizeExtraSmall
                    font.bold: true
                    color: bar.ink
                }
                // A tab opened: a turn clockwise; one closed: back the other way (as Jolla's).
                property int count: app.tabs.count
                property int _was: app.tabs.count
                onCountChanged: {
                    page.barShown = true // a tab opened behind: its only sign is here
                    turn.from = 0
                    turn.to = tabsButton.count > tabsButton._was ? 360 : -360
                    tabsButton._was = tabsButton.count
                    turn.restart()
                }
            }
            Item {
                id: back
                readonly property bool active: !!page.web && !page.empty && (page.web.canGoBack || page.web.canGoForward)
                width: active ? buttons.middle : 0; height: parent.height
                opacity: active ? 1 : 0
                clip: true
                Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.InOutQuad } }
                Behavior on opacity { FadeAnimation {} }
                Icon {
                    anchors.centerIn: parent
                    source: "image://theme/icon-m-back"
                    color: bar.ink
                    opacity: page.web && page.web.canGoBack ? 1 : Theme.opacityLow
                }
            }
            Item {
                id: padlock
                readonly property bool safe: bar.url.indexOf("https://") === 0
                width: bar.url !== "" ? Theme.iconSizeSmall + 2 * Theme.paddingSmall : 0; height: parent.height
                visible: width > 0
                Icon {
                    anchors.centerIn: parent
                    source: padlock.safe ? "image://theme/icon-s-outline-secure" : "image://theme/icon-s-filled-warning"
                    color: padlock.safe ? bar.ink : Theme.errorColor
                }
            }
            Item {
                id: address
                width: buttons.width - tabsButton.width - back.width - forward.width - padlock.width - stop.width - menuButton.width
                height: parent.height
                // The site, its end always in view (it says whose the page is), then the rest, dimmed.
                Label {
                    id: site
                    readonly property string host: bar.url === "" ? "" : store.host(bar.url, true).replace(/^www\./, "") // qmllint disable unqualified
                    x: bar.url === "" ? Theme.paddingMedium : Theme.paddingSmall
                    width: Math.min(implicitWidth, parent.width - x)
                    height: parent.height
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideLeft
                    text: page.empty ? qsTr("Search or address") : bar.url === "" ? qsTr("Loading") : host || bar.url.slice(0, 200)
                    color: page.empty ? Qt.rgba(bar.ink.r, bar.ink.g, bar.ink.b, 0.6) : bar.ink
                }
                Label {
                    anchors { left: site.right; right: parent.right }
                    height: parent.height
                    visible: width > 0 // no room left by a long site: Silica draws a text of no width whole, over the menu
                    verticalAlignment: Text.AlignVCenter
                    truncationMode: TruncationMode.Fade
                    text: site.host === "" ? "" : bar.url.replace(/^\w+:\/\/[^\/?#]*/, "").replace(/^\/$/, "")
                    color: Qt.rgba(bar.ink.r, bar.ink.g, bar.ink.b, 0.6)
                }
            }
            Item {
                id: stop
                readonly property bool active: !!page.web && !page.empty && page.web.loading
                width: active ? buttons.middle : 0; height: parent.height
                opacity: active ? 1 : 0
                clip: true
                Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.InOutQuad } }
                Behavior on opacity { FadeAnimation {} }
                Icon { anchors.centerIn: parent; source: "image://theme/icon-m-reset"; color: bar.ink }
            }
            Item {
                id: forward
                readonly property bool active: !!page.web && !page.empty && page.web.canGoForward
                width: active ? buttons.middle : 0; height: parent.height
                opacity: active ? 1 : 0
                clip: true
                Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.InOutQuad } }
                Behavior on opacity { FadeAnimation {} }
                Icon { anchors.centerIn: parent; source: "image://theme/icon-m-forward"; color: bar.ink }
            }
            Item {
                id: menuButton
                width: Theme.itemSizeMedium; height: parent.height
                Icon { anchors.centerIn: parent; source: "image://theme/icon-m-menu"; color: bar.ink }
            }
        }

        // One area over the bar: a tap goes to the button under the finger, a swipe along it
        // goes back (to the right) or forward (to the left), its button lit once it would; slid
        // up off the bar, neither.
        MouseArea {
            id: tap
            anchors.fill: parent
            property real x0
            property bool swiping
            property bool held
            property bool off // the finger is above the bar
            property int way  // the swipe's: 1 back, -1 forward
            property Item hit: null
            readonly property Item lit: !pressed || off ? null : swiping ? (way > 0 ? back : way < 0 ? forward : null) : hit
            onPressed: function (m) {
                x0 = m.x; swiping = false; held = false; off = false; way = 0
                hit = buttons.childAt(m.x - buttons.x, m.y)
                if (hit === back && !page.web.canGoBack) hit = null
            }
            onPositionChanged: function (m) {
                var dx = m.x - x0
                if (Math.abs(dx) > Theme.startDragDistance) swiping = true
                off = m.y < -Theme.paddingLarge
                way = dx > width / 5 && page.web && page.web.canGoBack ? 1
                    : dx < -width / 5 && page.web && page.web.canGoForward ? -1 : 0
            }
            onPressAndHold: if (hit === address && bar.url !== "" && !swiping && !off) {
                held = true
                Clipboard.text = bar.url
                app.notice(qsTr("Address copied"))
            }
            onReleased: {
                if (off) return
                if (way > 0) page.web.goBack()
                else if (way < 0) page.web.goForward()
                if (way !== 0 || held || swiping) return
                if (hit === tabsButton) page.showTabs()
                else if (hit === back) page.web.goBack()
                else if (hit === forward) page.web.goForward()
                else if (hit === padlock) page.siteInfo()
                else if (hit === address) page.openAddress(false)
                else if (hit === stop) page.web.stop()
                else if (hit === menuButton) page.openMenu()
            }
        }
    }

    function openMenu(zoomNow) { // zoomNow: this site's zoom just set (it is saved a moment later)
        var w = page.web, u = w && !page.empty ? w.url.toString() : "", t = w ? w.title : ""
        var marked = u !== "" && store.isBookmarked(u) // qmllint disable unqualified
        var host = store.host(u).replace(/^www\./, "") // qmllint disable unqualified
        var desktops = store.settings.desktopSites, desktop = desktops.indexOf(host) >= 0 // qmllint disable unqualified
        // This site's zoom: a step along Falkon's levels; the default zoom again: the site's own goes.
        var levels = store.zoomLevels(), base = store.settings.zoom // qmllint disable unqualified
        var zooms = levels.concat(levels.indexOf(base) < 0 ? [base] : []).sort(function (a, b) { return a - b })
        var zoom = zoomNow || (u !== "" ? (store.siteAttributes(u).zoom || base) : base) // qmllint disable unqualified
        var step = function (up) {
            var next = up ? zooms.filter(function (z) { return z > zoom })[0] : zooms.filter(function (z) { return z < zoom }).pop()
            if (next === undefined) return
            store.setSiteOption(u, "zoom_level", next === base ? -1 : levels.indexOf(next)) // qmllint disable unqualified
            page.openMenu(next) // the row shows the new zoom
        }
        // An empty tab (the Speed Dial): no page, so only the rows that need none.
        var pageRows = u === "" ? [] : [
            { icon: "image://theme/icon-m-search-on-page", text: qsTr("Find in page"), action: function () { page.finding = true } },
            { icon: "image://theme/icon-m-document", text: qsTr("Reader mode"), checked: !!w && w.reading, action: function () { w.read(!w.reading) } },
            { icon: u !== "" && store.hasDial(u) ? "image://theme/icon-m-remove" : "image://theme/icon-m-add-to-grid", // qmllint disable unqualified
              text: u !== "" && store.hasDial(u) ? qsTr("Remove from Speed Dial") : qsTr("Add to Speed Dial"), // qmllint disable unqualified
              action: function () {
                  if (store.hasDial(u)) { store.removeDial(u); app.notice(qsTr("Removed from Speed Dial")) } // qmllint disable unqualified
                  else { store.addDial(u, t); w.keepIcon(); app.notice(qsTr("Added to Speed Dial")) } // qmllint disable unqualified
              } },
            // This site's desktop pages: a switch, its light at the end, as Jolla's browser menu.
            { icon: "image://theme/icon-m-computer", text: qsTr("Desktop site"), checked: desktop, action: function () {
                  store.set("desktopSites", desktop ? desktops.filter(function (d) { return d !== host }) : desktops.concat([host])) // qmllint disable unqualified
                  w.reload()
              } },
            { icon: "image://theme/icon-m-scale", text: qsTr("Zoom"), value: zoom + " %",
              buttons: [{ icon: "image://theme/icon-m-remove", enabled: zoom > zooms[0], action: function () { step(false) } },
                        { icon: "image://theme/icon-m-add", enabled: zoom < zooms[zooms.length - 1] && w.zoomFactor < 5, action: function () { step(true) } }] }
        ]
        // The page's own search engines first: last, they pushed the other rows up.
        var engines = u === "" ? [] : w.searchLinks.filter(function (l) {
            return !store.engines.some(function (e) { return e.name === l.title }) // qmllint disable unqualified
        }).map(function (l) {
            return { icon: "image://theme/icon-m-search", text: qsTr("Add search engine %1").arg(l.title || host), action: function () { store.addEngineFrom(l.url) } } // qmllint disable unqualified
        })
        sheet.open("", engines.concat(pageRows, [
            { icon: "image://theme/icon-m-favorite", text: qsTr("Bookmarks"), gap: u !== "", action: function () { pageStack.push(Qt.resolvedUrl("BookmarksPage.qml")) } },
            { icon: "image://theme/icon-m-history", text: qsTr("History"), action: function () { pageStack.push(Qt.resolvedUrl("HistoryPage.qml")) } },
            { icon: "image://theme/icon-m-setting", text: qsTr("Settings"), action: function () { pageStack.push(Qt.resolvedUrl("SettingsPage.qml")) } }
        ]), u === "" ? [] : [
            { icon: w && w.loading ? "image://theme/icon-m-reset" : "image://theme/icon-m-refresh",
              action: function () { if (w.loading) w.stop(); else w.reload() } },
            { icon: marked ? "image://theme/icon-m-favorite-selected" : "image://theme/icon-m-favorite", highlighted: marked,
              action: function () {
                  store.toggleBookmark(u, t) // qmllint disable unqualified
                  app.notice(marked ? qsTr("Bookmark removed") : qsTr("Bookmarked"))
              } },
            { icon: "image://theme/icon-m-share", action: function () { page.share(u, t) } }
        ], { keep: !!zoomNow })
    }

    // The padlock: the connection, as Falkon's site info (SiteInfoWidget): the host, encrypted or
    // not, a certificate error let through (forget it), then the site's settings. (Qt gives a
    // page's certificate only on an error: no issuer here.)
    function siteInfo() {
        var u = bar.url, host = store.host(u, true) // qmllint disable unqualified
        var trusted = store.sslAllowed(u) // qmllint disable unqualified
        var rows = []
        if (trusted) rows.push({ icon: "image://theme/icon-m-clear", text: qsTr("Forget the certificate exception"), action: function () {
            store.forgetSsl(u) // qmllint disable unqualified
        } })
        rows.push({ icon: "image://theme/icon-m-browser-permissions", text: qsTr("Site settings"), action: function () { pageStack.push(Qt.resolvedUrl("SitePage.qml"), { url: u }) } })
        sheet.open(host + "\n" + (u.indexOf("https://") !== 0 ? qsTr("Not encrypted (http)")
                                  : trusted ? qsTr("Encrypted, a certificate error always allowed") : qsTr("Encrypted")), rows)
    }

    function linkMenu(r) {
        var link = r.linkUrl.toString(), media = r.mediaUrl.toString()
        var rows = []
        if (link !== "") {
            // The user's tap opens web pages, never a file of the phone's the page points at.
            if (/^https?:/.test(link)) rows.push({ icon: "image://theme/icon-m-tab-new", text: qsTr("Open in new tab"), action: function () { app.openTab(link, true) } })
            rows.push({ icon: "image://theme/icon-m-clipboard", text: qsTr("Copy link"), action: function () { Clipboard.text = link; app.notice(qsTr("Link copied")) } })
            rows.push({ icon: "image://theme/icon-m-share", text: qsTr("Share link"), action: function () { page.share(link, r.linkText) } })
        }
        if (media !== "" && r.mediaType === ContextMenuRequest.MediaTypeImage) {
            if (/^(https?:|data:image\/)/.test(media)) rows.push({ icon: "image://theme/icon-m-tab-new", text: qsTr("Open image in new tab"), action: function () { app.openTab(media, true) } })
            rows.push({ icon: "image://theme/icon-m-clipboard", text: qsTr("Copy image address"), action: function () { Clipboard.text = media; app.notice(qsTr("Address copied")) } })
            rows.push({ icon: "image://theme/icon-m-device-download", text: qsTr("Save image"), action: function () { store.askNextDownload(); page.web.triggerWebAction(WebEngineView.DownloadImageToDisk) } }) // qmllint disable unqualified
        }
        sheet.open(link || media, rows)
    }

    // A question on the sheet: one of the rows, or a tap outside (dismissed()). One at a time, never
    // over another sheet; a tab's (view) waits until that tab is shown, and goes with it.
    property var _asks: []
    property var _asking: null
    function ask(message, rows, dismissed, view) {
        if (_asks.length >= 10) { if (dismissed) dismissed(); return }
        _asks.push({ message: message, rows: rows, dismissed: dismissed, view: view })
        _nextAsk()
    }
    function _nextAsk() {
        if (_asking || sheet.opened) return
        _asks = _asks.filter(function (a) { return a.view === undefined || (a.view && a.view.shown !== undefined) })
        var i = _asks.findIndex(function (a) { return a.view === undefined || a.view.shown })
        if (i < 0) return
        var asked = _asks.splice(i, 1)[0]
        _asking = asked
        sheet.open(asked.message, asked.rows.map(function (row) {
            return { text: row.text, action: function () { asked.answered = true; row.action() } }
        }), [], { ask: true })
    }
    Connections {
        target: sheet
        function onClosed() {
            var asked = page._asking
            page._asking = null
            if (asked && !asked.answered && asked.dismissed) asked.dismissed()
            Qt.callLater(page._nextAsk)
        }
    }

    // A link for another app: only when the user says so (Falkon's WebPage).
    function askExternal(url, view) {
        ask(qsTr("%1 wants to open another app:").arg(store.host(view.url, true) || qsTr("This page")) + "\n" + url.toString().slice(0, 200), [ // qmllint disable unqualified
            { text: qsTr("Open"), action: function () { Qt.openUrlExternally(url) } },
            { text: qsTr("Cancel"), action: function () {} }
        ], null, view)
    }

    function jsDialog(r, view) {
        var words = (store.host(r.securityOrigin, true) || qsTr("This page")) + "\n" + r.message // who speaks // qmllint disable unqualified
        // A tap outside: an alert is read (accepted), a question is answered no.
        var ok = function () { r.dialogAccept() }, no = function () { r.dialogReject() }
        if (r.type === JavaScriptDialogRequest.DialogTypeAlert) ask(words, [{ text: qsTr("OK"), action: ok }], ok, view)
        else if (r.type === JavaScriptDialogRequest.DialogTypeConfirm || r.type === JavaScriptDialogRequest.DialogTypeBeforeUnload)
            ask(words, [{ text: qsTr("OK"), action: ok }, { text: qsTr("Cancel"), action: no }], no, view)
        else no()
    }

    // A site asks for a permission its settings leave to the user (Falkon's notification bar).
    function askPermission(r, view) {
        var host = store.host(r.origin, true) // qmllint disable unqualified
        function answer(allow, remember) { return function () { store.answerPermission(r, allow, remember) } } // qmllint disable unqualified
        ask(qsTr("%1 asks: %2").arg(host).arg(store.permissionName(r)), [ // qmllint disable unqualified
            { text: qsTr("Allow"), action: answer(true, false) },
            { text: qsTr("Always allow"), action: answer(true, true) },
            { text: qsTr("Always deny"), action: answer(false, true) }
        ], answer(false, false), view)
    }

    // A certificate the engine refuses (Falkon's SslErrorDialog): go back, go on once, or
    // always for this site with this certificate (Store::allowSsl()).
    function askCertificate(e, view) {
        var host = store.host(e.url, true) // qmllint disable unqualified
        var no = function () { e.rejectCertificate() }
        if (!e.overridable) { no(); app.notice(qsTr("%1: %2").arg(host).arg(e.description), true); return }
        ask(qsTr("%1 is not safe: %2").arg(host).arg(e.description), [
            { text: qsTr("Go back"), action: no },
            { text: qsTr("Go on this time"), action: function () { e.acceptCertificate() } },
            { text: qsTr("Always go on to %1").arg(host), action: function () { store.allowSsl(e); e.acceptCertificate() } } // qmllint disable unqualified
        ], no, view)
    }

    // A user script downloaded (a tap on its link): install it? (Falkon's GM_AddScriptDialog)
    Connections {
        target: store.greasemonkey // qmllint disable unqualified
        function onInstallAsked(name, description, from, sites, files) {
            var gm = store.greasemonkey // qmllint disable unqualified
            page.ask(qsTr("Install the user script %1 from %2?").arg(name.slice(0, 80)).arg(from) + "\n"
                     + (sites.length === 0 ? qsTr("It runs on every site.") : qsTr("It runs on: %1").arg(sites.slice(0, 5).join(", ").slice(0, 200) + (sites.length > 5 ? "…" : "")))
                     + (files.length > 0 ? "\n" + qsTr("It loads scripts from: %1").arg(files.slice(0, 5).join(", ")) : "")
                     + (description ? "\n" + description.slice(0, 200) : ""), [
                { text: qsTr("Install"), action: function () { gm.answerInstall(true) } },
                { text: qsTr("Cancel"), action: function () { gm.answerInstall(false) } }
            ], function () { gm.answerInstall(false) })
        }
        function onNotice(message) { app.notice(message, true) }
    }

    // A list in the page tapped: its options on the sheet, the one chosen in view.
    Connections {
        target: store // qmllint disable unqualified
        function onSelectAsked(label, index, options) {
            var w = page.web
            if (!w || page._asking) return
            Qt.inputMethod.hide() // a field left for the list
            var rows = options.map(function (o) {
                return o.index < 0 ? { text: o.text, heading: true }
                     : { text: o.text, wrap: true, highlighted: o.index === index, enabled: o.enabled, action: function () {
                         w.runJavaScript("window._fuyoPick && _fuyoPick(" + Number(o.index) + ")", WebEngineScript.ApplicationWorld)
                     } }
            })
            sheet.open(label, rows, [], { at: rows.findIndex(function (r) { return !!r.highlighted }) })
        }
    }

    // A download, when the settings say to ask first; a search engine added from a page.
    Connections {
        target: store // qmllint disable unqualified
        // A login form sent: keep its password? (Falkon's AutoFillNotification)
        function onPasswordAsk(id, host, username, update) {
            function answer(a) { return function () { store.answerPassword(id, a) } } // qmllint disable unqualified
            page.ask(update ? qsTr("Update the password for %1 on %2?").arg(username || qsTr("this login")).arg(host)
                            : qsTr("Save the password for %1 on %2?").arg(username || qsTr("this login")).arg(host), [
                { text: update ? qsTr("Update") : qsTr("Save"), action: answer(1) },
                { text: qsTr("Never on this site"), action: answer(2) }
            ], answer(0))
        }
        function onEngineAdded(name) {
            app.notice(name !== "" ? qsTr("Search engine %1 added").arg(name) : qsTr("This site's search engine could not be read"), true)
        }
        // Where to? Sailfish's folder picker at once; no folder, no download (and no word of it).
        function onDownloadAsk(id, name, bytes) {
            try {
                let folder = pageStack.push(Qt.createQmlObject("import QtQuick; import Sailfish.Pickers 1.0; Component { FolderPickerDialog {} }", page),
                                            { title: name + (bytes > 0 ? " (" + Format.formatFileSize(bytes) + ")" : "") })
                folder.accepted.connect(function () { store.answerDownload(id, folder.selectedPath) }) // qmllint disable unqualified
                folder.rejected.connect(function () { store.answerDownload(id, "") }) // qmllint disable unqualified
            } catch (e) { // Keel's pickers missing: the Downloads folder
                console.warn("pickers:", e)
                store.answerDownload(id, store.settings.downloads) // qmllint disable unqualified
            }
        }
    }

    // A file to upload: Sailfish's own pickers, as Jolla's browser opens them (Jolla's
    // PickerCreator, in Keel's Sailfish.WebView.Pickers: the page by the accepted type, one or
    // several files); a folder: Sailfish's folder picker. The page gets the paths, or a no.
    function pickFiles(r) {
        var types = r.acceptedMimeTypes || []
        function all(prefix) { return types.length > 0 && types.every(function (t) { return t.indexOf(prefix) === 0 }) }
        var mime = all("image/") ? "image/*" : all("audio/") ? "audio/*" : all("video/") ? "video/*" : ""
        try {
            if (r.mode === FileDialogRequest.FileModeUploadFolder) {
                let folder = pageStack.push(Qt.createQmlObject("import QtQuick; import Sailfish.Pickers 1.0; Component { FolderPickerDialog {} }", page))
                folder.accepted.connect(function () { r.dialogAccept([folder.selectedPath]) })
                folder.rejected.connect(function () { r.dialogReject() })
            } else if (r.mode === FileDialogRequest.FileModeOpen || r.mode === FileDialogRequest.FileModeOpenMultiple) {
                let reply = geckoReply(function (data) {
                    var paths = (data.items || []).filter(function (p) { return p !== "" })
                    if (data.accepted && paths.length > 0) r.dialogAccept(paths); else r.dialogReject()
                })
                Qt.createQmlObject("import QtQuick; import Sailfish.WebView.Pickers 1.0; Component { PickerCreator {} }", page)
                    .createObject(page, { contentItem: reply, mimeType: mime, pageStack: pageStack,
                                          mode: r.mode === FileDialogRequest.FileModeOpenMultiple ? 3 : 0 }) // Gecko's nsIFilePicker modes
            } else {
                r.dialogReject()
            }
        } catch (e) { // Keel's pickers missing (shipwright-keel-platform-webview)
            console.warn("pickers:", e)
            r.dialogReject()
            app.notice(qsTr("Install Sailfish's pickers to upload files"), true)
        }
    }
    // A colour field: Jolla's colour picker, answered the same way.
    function pickColor(r) {
        var reply = geckoReply(function (data) { if (data.accepted) r.dialogAccept(data.color); else r.dialogReject() })
        try {
            let comp = Qt.createQmlObject("import QtQuick; import Sailfish.WebView.Pickers 1.0; Component { WebColorPickerPage {} }", page)
            pageStack.push(comp, { contentItem: reply, initialColor: r.color.toString() })
        } catch (e) {
            console.warn("pickers:", e)
            r.dialogReject()
        }
    }

    // Jolla's pickers answer a Gecko page (contentItem.sendAsyncMessage): this stands in for it.
    function geckoReply(answer) {
        var o = Qt.createQmlObject("import QtQml; QtObject { property var answer; function sendAsyncMessage(name, data) { answer(data); destroy() } }", page)
        o.answer = answer
        return o
    }

    function share(u, t) { _share({ "type": "text/x-url", "linkTitle": t || u, "status": u }) }
    function shareText(t) { _share({ "type": "text/plain", "name": t, "data": t, "status": t }) } // as Jolla's browser
    function _share(resource) {
        shareAction.mimeType = resource.type
        shareAction.resources = [resource]
        app.sharing = true
        shareAction.trigger()
    }
    ShareAction {
        id: shareAction
        title: qsTr("Share")
    }

    // Find in page: a strip of glass at the top (clear of the keyboard), as Falkon's search
    // bar: the words, previous, next, how many; closing it clears the marks.
    property bool finding
    property string findCount
    onFindingChanged: if (!finding && web) { web.findText(""); findCount = "" }
    // Another tab: the bar shows (that tab may not scroll, so no scroll up would bring it back).
    Connections { target: app; function onCurrentChanged() { page.finding = false; page.barShown = true; selection.close(); Qt.callLater(page._nextAsk) } }
    Item {
        id: findBar
        width: parent.width
        height: Theme.itemSizeMedium
        y: page.finding ? page.notch : -height
        visible: y > -height
        Behavior on y { NumberAnimation { duration: 180; easing.type: Easing.InOutQuad } }
        Glass { source: content }
        SearchField {
            id: findField
            anchors { left: parent.left; right: count.left; verticalCenter: parent.verticalCenter }
            placeholderText: qsTr("Find in page")
            inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
            canHide: false
            EnterKey.iconSource: "image://theme/icon-m-down"
            EnterKey.onClicked: if (page.web) page.web.findText(text)
            onTextChanged: if (page.web) { page.web.findText(text); if (text === "") page.findCount = "" }
            Connections {
                target: page
                function onFindingChanged() { if (page.finding) { findField.text = ""; findField.forceActiveFocus() } }
            }
        }
        Label {
            id: count
            anchors { right: up.left; verticalCenter: parent.verticalCenter }
            text: page.findCount
            color: Theme.secondaryColor
            font.pixelSize: Theme.fontSizeSmall
        }
        IconButton {
            id: up
            anchors { right: down.left; verticalCenter: parent.verticalCenter }
            icon.source: "image://theme/icon-m-up"
            enabled: findField.text !== ""
            onClicked: page.web.findText(findField.text, WebEngineView.FindBackward)
        }
        IconButton {
            id: down
            anchors { right: close.left; verticalCenter: parent.verticalCenter }
            icon.source: "image://theme/icon-m-down"
            enabled: findField.text !== ""
            onClicked: page.web.findText(findField.text)
        }
        IconButton {
            id: close
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            icon.source: "image://theme/icon-m-clear"
            onClicked: page.finding = false
        }
    }

    // The notch's band, and the page's top corners rounded under it as the screen's own (a black
    // ring whose inner edge has the corner's radius), as the patch draws them.
    Rectangle {
        width: parent.width
        height: page.notch
        visible: height > 0
        z: 200
        color: "black"
        Item {
            id: corners
            readonly property real radius: Screen.bottomLeftCorner && Screen.bottomLeftCorner.radius > 0
                                           ? Screen.bottomLeftCorner.radius : Theme.paddingLarge * 3
            y: parent.height
            width: parent.width
            height: radius
            Repeater {
                model: 2
                Item {
                    width: corners.radius
                    height: corners.radius
                    x: index === 0 ? 0 : corners.width - width
                    clip: true
                    Rectangle {
                        x: index === 0 ? -corners.radius : -2 * corners.radius
                        y: -corners.radius
                        width: 4 * corners.radius
                        height: 4 * corners.radius
                        radius: 2 * corners.radius
                        color: "transparent"
                        border { color: "black"; width: corners.radius }
                        antialiasing: true
                    }
                }
            }
        }
    }

    Address {
        id: entry
        under: content
        empty: page.empty
        ceiling: page.notch
        keyboard: page.keyboard
        onGo: function (text, newTab) { page.load(text, newTab) }
        onHold: function (url, name, folder) { page.dialMenu(url, name, folder) }
    }
    SelectionBar {
        id: selection
        under: content
        ceiling: page.notch
        onShare: function (text) { page.shareText(text) }
    }
    Sheet { id: sheet; under: content; cutout: page.orientation === Orientation.LandscapeInverted ? Screen.topCutout.height : 0 }
    RemorsePopup { id: remorse }
}
