import QtQuick 6.4
import Sailfish.Silica 1.0

// The address, over the page: the field at the foot, on the keyboard, on glass. Typing lists over it the bookmarks and history that match (often and lately
// visited first, the best next to the field, under the thumb), then the search engine's
// suggestions (Falkon's order). Over a loaded page the Speed Dial shows until a key is typed (an
// empty tab has its own over it). A tap outside closes it; on an empty tab, the keyboard closed
// with nothing typed too. On its own page (onPage: a new tab, NewTabPage) it stays open: no tap
// outside, no swipe down; the page's back cancels.
Item {
    id: panel

    property Item under // the page, blurred on the glass
    property bool empty // an empty tab: its own Speed Dial shows over the field
    property real ceiling // the highest the panel goes (under the notch's band)
    property real keyboard // its height, where it comes over the page (on NewTabPage the page ends above it: 0)
    property bool opened
    property bool onPage // on NewTabPage: always open, its glass the whole page
    property real air // kept clear at the top (NewTabPage: the back dot's band)
    property bool newTab
    property string text
    property string typed // the field's text
    readonly property bool typing: typed !== "" && typed !== text
    property var local: []     // bookmarks and history
    property var suggested: [] // the engine's suggestions for the field's text
    readonly property var matches: local.concat(suggested.map(function (s) { return { suggestion: s } }))
    // An engine's shortcut typed first ("w kyo"): its suggestions search with it too.
    readonly property string prefix: {
        var first = typed.split(" ")[0]
        return typed.indexOf(" ") > 0 && store.engines.some(function (e) { return e.shortcut === first }) ? first + " " : "" // qmllint disable unqualified
    }
    signal go(string text, bool newTab)
    signal hold(string url, string name, string folder) // a long press on a dial

    function open(t, nt) {
        text = t
        newTab = !!nt
        field.text = t
        dials.folder = ""
        opened = true
        field.forceActiveFocus()
        field.selectAll()
    }
    function close() {
        if (!opened) return
        opened = false
        field.focus = false
        Qt.inputMethod.hide() // the keyboard goes with it
        lookup.stop() // the matches stay as they are till it is out of sight
    }
    // A swipe down on the field or the glass takes the panel along: past half a row it closes,
    // else it goes back.
    function swiped() {
        if (box.pull > Theme.itemSizeSmall / 2) close()
        box.pull = 0
    }
    function enter(t) {
        var nt = newTab
        close()
        go(t, nt)
    }

    anchors.fill: parent
    visible: box.shown > 0
    z: 90

    Connections {
        target: store // qmllint disable unqualified
        function onSuggestions(text, completions) { if (panel.opened && text === panel.typed) panel.suggested = completions }
        // The history's matches, found off the screen's thread: after the bookmarks, each
        // address once.
        function onHistoryFound(text, rows) {
            if (!panel.opened || text !== panel.typed || !panel.typing) return
            var seen = {}
            panel.local.forEach(function (m) { seen[m.url] = true })
            panel.local = panel.local.concat(rows.filter(function (h) { return !seen[h.url] && (seen[h.url] = true) }))
        }
    }
    // The matches a short pause after the last key, not at each one.
    Timer {
        id: lookup
        interval: 150
        onTriggered: {
            panel.local = panel.typing ? panel.find(panel.typed) : []
            if (panel.typing) {
                store.findHistory(panel.typed, 8) // qmllint disable unqualified
                store.suggest(panel.typed) // qmllint disable unqualified
            }
        }
    }

    // The matches in a ListModel filled in place, the list's current row cleared once: a new
    // model (or rows coming into an empty one) made its first row current, which took the
    // field's focus, and the keyboard closed at each letter (as Ryūgin's lists).
    ListModel { id: rows }
    function fill() {
        rows.clear()
        if (typing) matches.forEach(function (m) {
            rows.append({ url: m.url || "", title: m.title || "", bookmark: !!m.bookmark, suggestion: m.suggestion || "" })
        })
    }
    onMatchesChanged: fill()
    onTypingChanged: fill()

    // A tap outside closes it; on an empty tab with nothing typed, it goes to the Speed Dial under.
    MouseArea {
        anchors.fill: parent
        enabled: panel.opened && !panel.onPage && (panel.typing || !panel.empty)
        onClicked: panel.close()
    }

    readonly property bool _dials: !typing && !empty

    Item {
        id: box
        width: parent.width
        height: panel.onPage ? panel.height - panel.ceiling : foot.height + Math.min(room, wanted)
        // It comes from the page's foot up to the keyboard, and leaves in one slide, down past the
        // foot, from where it was: the keyboard fades meanwhile, the page and its bar stand still.
        property real shown: panel.opened || panel.onPage ? 1 : 0 // on its page: there from the start, no slide
        property real seat // the keyboard's height under it, kept as it leaves
        property real pull // the finger's, down
        Binding { target: box; property: "seat"; value: panel.keyboard; when: panel.opened; restoreMode: Binding.RestoreNone }
        onShownChanged: if (shown === 0 && !panel.opened) {
            seat = 0
            panel.local = []
            panel.suggested = []
        }
        readonly property real room: panel.height - seat - panel.ceiling - panel.air - foot.height // over the field
        readonly property real wanted: panel.typing ? list.contentHeight : panel._dials && store.dials.length > 0 ? dialView.contentHeight : 0 // qmllint disable unqualified
        y: panel.height - (height + seat) * shown + pull
        // Silica's docked panel's (DockedPanel.qml); the pull's is the same, or a swipe down would turn back up.
        Behavior on shown { NumberAnimation { duration: 500; easing.type: Easing.OutQuad } }
        Behavior on seat { enabled: panel.opened; NumberAnimation { duration: 200; easing.type: Easing.InOutQuad } } // Silica's
        Behavior on pull { enabled: !swipe.active && !grip.active; NumberAnimation { duration: 500; easing.type: Easing.OutQuad } }
        Glass { source: panel.under; contrast: -0.5 } // legible over a busy page, still glass
        MouseArea { anchors.fill: parent } // a tap on the panel stays there
        // A swipe down anywhere on it takes it along (swiped()); a handler, so it sees the touch the
        // field and the rows take, and takes it over once the finger moves. A list longer than
        // the panel scrolls instead, and closes it pulled past its end.
        DragHandler {
            id: swipe
            target: null
            xAxis.enabled: false
            enabled: panel.opened && !panel.onPage && dials.lifted < 0 && !(list.visible && list.contentHeight > list.height)
                     && !(dialView.visible && dialView.contentHeight > dialView.height)
            onActiveTranslationChanged: if (active) box.pull = Math.max(0, activeTranslation.y)
            onActiveChanged: if (!active) panel.swiped()
        }

        SilicaListView {
            id: list
            interactive: contentHeight > height // fits: the swipe is the panel's
            boundsBehavior: Flickable.DragOverBounds // Silica stops at the ends: then onDragEnded never closed it
            verticalLayoutDirection: ListView.BottomToTop // the best match next to the field
            anchors { bottom: foot.top; left: parent.left; right: parent.right }
            height: Math.min(box.room, contentHeight)
            visible: panel.typing
            clip: true
            currentIndex: -1
            model: rows
            onDragEnded: if (!panel.onPage && verticalOvershoot < -Theme.itemSizeSmall / 2) panel.close() // pulled down past its top
            delegate: BackgroundItem {
                width: list.width
                height: model.suggestion ? Theme.itemSizeSmall : Theme.itemSizeMedium
                onClicked: panel.enter(model.suggestion ? panel.prefix + model.suggestion : model.url)
                Icon {
                    id: searchIcon
                    visible: !!model.suggestion
                    x: Theme.horizontalPageMargin
                    anchors.verticalCenter: parent.verticalCenter
                    source: "image://theme/icon-m-search"
                    highlighted: parent.highlighted
                }
                Label {
                    visible: !!model.suggestion
                    anchors { left: searchIcon.right; leftMargin: Theme.paddingMedium; right: parent.right; rightMargin: Theme.horizontalPageMargin; verticalCenter: parent.verticalCenter }
                    text: model.suggestion || ""
                    truncationMode: TruncationMode.Fade
                    color: highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                }
                Column {
                    visible: !model.suggestion
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    anchors.verticalCenter: parent.verticalCenter
                    Label {
                        width: parent.width
                        text: model.title || model.url || ""
                        truncationMode: TruncationMode.Fade
                        color: highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                    Label {
                        width: parent.width
                        text: (model.bookmark ? "★ " : "") + (model.url || "").replace(/^https?:\/\/(www\.)?/, "")
                        truncationMode: TruncationMode.Fade
                        font.pixelSize: Theme.fontSizeExtraSmall
                        color: highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                    }
                }
            }
            VerticalScrollDecorator {}
        }

        SilicaFlickable {
            id: dialView
            interactive: contentHeight > height // fits: the swipe is the panel's
            boundsBehavior: Flickable.DragOverBounds // Silica stops at the ends: then onDragEnded never closed it
            anchors { bottom: foot.top; left: parent.left; right: parent.right }
            height: Math.min(box.room, contentHeight)
            visible: panel._dials && store.dials.length > 0 // qmllint disable unqualified
            clip: true
            contentHeight: dials.height + 2 * Theme.paddingLarge
            onDragEnded: if (!panel.onPage && verticalOvershoot < -Theme.itemSizeSmall / 2) panel.close() // pulled down past its top
            SpeedDial {
                id: dials
                x: Theme.horizontalPageMargin
                y: Theme.paddingLarge
                width: parent.width - 2 * x
                onOpen: function (url) { panel.enter(url) }
                onHold: function (url, name, folder) { panel.hold(url, name, folder) }
            }
            VerticalScrollDecorator {}
        }

        // The field's band: a swipe down there takes the panel along even under a list that
        // scrolls (in landscape the Speed Dial outgrows the panel, which turned the one above off).
        Item {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: Theme.paddingLarge + field.height
            z: 1 // over the field: the handler sees the touch first, the field still takes it
            DragHandler {
                id: grip
                target: null
                xAxis.enabled: false
                enabled: panel.opened && !panel.onPage && dials.lifted < 0
                onActiveTranslationChanged: if (active) box.pull = Math.max(0, activeTranslation.y)
                onActiveChanged: if (!active) panel.swiped()
            }
        }

        TextField {
            id: field
            anchors.bottom: parent.bottom
            width: parent.width
            placeholderText: qsTr("Search or address")
            inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
            EnterKey.iconSource: "image://theme/icon-m-enter-accept"
            EnterKey.onClicked: panel.enter(text)
            onTextChanged: {
                panel.typed = text
                panel.suggested = []
                if (!panel.typing) panel.local = []
                lookup.restart()
            }
            // The keyboard closed with nothing typed on an empty tab (the field alone): done. With
            // the dials shown, a tap on one (a folder) takes the focus: they stay.
            onActiveFocusChanged: if (!activeFocus && panel.opened && !panel.typing && !panel._dials) panel.close()
            rightItem: IconButton {
                visible: field.text !== ""
                icon.source: "image://theme/icon-m-input-clear"
                onClicked: field.text = ""
            }
        }
    }

    // The bookmarks that match (the history's follow, onHistoryFound); each address once.
    function find(t) {
        var out = [], seen = {}
        store.searchBookmarks(t, 5).forEach(function (b) { // qmllint disable unqualified
            if (!seen[b.url]) {
                seen[b.url] = true
                out.push({ url: b.url, title: b.title, bookmark: true })
            }
        })
        return out
    }
}
