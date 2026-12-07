import QtQuick 6.4
import Sailfish.Silica 1.0

// The Speed Dial (the bookmarks' "Speed Dial" folder, as Vivaldi keeps it: Store::dials()): the
// sites' icons, 4 across, each on a disc of its colour (the icon's own, as the site's colour:
// WebTab), the name under it; no icon yet: its first letter. A folder (a subfolder, one level) is
// one disc with its first four icons; a tap opens it, its first tile leads back. A long press
// lifts a tile and a drag moves it: let go over a tile's edge, it takes that place (a bar shows
// where); over a dial's middle, the two make a folder (its name asked; it grows to show it); over
// a folder's, it goes in; in a folder, onto its back tile: out to the top level. No folder in a
// folder. Let go without moving: the dial's menu (hold).
Grid {
    id: grid

    signal open(string url)
    signal hold(string url, string name, string folder)
    property string folder // the folder open, "" for the top level

    readonly property int across: 4
    readonly property real tile: (width - (across - 1) * spacing) / across
    columns: across
    spacing: Theme.paddingMedium

    // The tiles: {url, name, folder} for a dial; {name, urls} for a folder; {back, name} first in one.
    readonly property var items: {
        var all = store.dials // qmllint disable unqualified
        if (folder !== "") {
            var f = all.find(function (d) { return d.dials && d.name === folder })
            return [{ back: true, name: folder }].concat(f ? f.dials.map(function (d) { return { url: d.url, name: d.name, folder: folder } }) : [])
        }
        return all.map(function (d) {
            return d.dials ? { name: d.name, urls: d.dials.map(function (x) { return x.url }) } : { url: d.url, name: d.name, folder: "" }
        })
    }
    // The folder open gone (its last dials out): back to the top level.
    Connections {
        target: store // qmllint disable unqualified
        function onDialsChanged() { if (grid.folder !== "" && !grid.folders().includes(grid.folder)) grid.folder = "" }
    }
    property int lifted: -1 // the tile held, by index
    property int over: -1   // the tile under it: where it lands
    property bool into      // over its middle (a folder), else at its edge
    property bool after     // at its right edge, else its left
    // The tile at a point of the grid, by its place in the layout (the held one aside).
    function tileAt(x, y, skip) {
        for (var i = 0; i < children.length; i++) {
            var c = children[i]
            if (c !== skip && c.tileIndex !== undefined && x >= c.x && x < c.x + c.width && y >= c.y && y < c.y + c.height)
                return c.tileIndex
        }
        return -1
    }
    // Where a held tile lands: over a tile's middle (into) or at its edge (before or after it).
    function aim(x, y, skip) {
        over = tileAt(x, y, skip)
        if (over < 0) return
        var c = children.find(function (k) { return k.tileIndex === over })
        var it = items, held = it[lifted], target = it[over]
        into = !held.urls && !target.back && folder === ""
               && Math.abs(x - c.x - c.width / 2) < c.width / 4 && Math.abs(y - c.y - c.height / 2) < c.height / 4
        after = x > c.x + c.width / 2
    }
    function drop(from, to, inside, behind) {
        var it = items, held = it[from], target = it[to]
        if (to < 0 || to === from) return
        if (target.back) { store.leaveFolder(held.url); return } // qmllint disable unqualified
        if (inside && target.urls) { store.joinFolder(held.url, target.name); return } // qmllint disable unqualified
        if (inside) { pageStack.push(nameDialog, { target: target.url, dragged: held.url }); return }
        var at = to + (behind ? 1 : 0) // its row once out of its place (a folder's back tile first)
        if (from < at) at--
        store.moveDial(held.urls ? "f:" + held.name : "u:" + held.url, folder !== "" ? at - 1 : at) // qmllint disable unqualified
    }
    // The folders there are, for a new one's name.
    function folders() {
        return store.dials.filter(function (d) { return !!d.dials }).map(function (d) { return d.name }) // qmllint disable unqualified
    }
    // A new folder's name, asked at once: one not taken (empty: "Folder").
    Component {
        id: nameDialog
        Dialog {
            id: ask
            property string target
            property string dragged
            readonly property string name: field.text.trim() || qsTr("Folder")
            // The folders as the dialog opens (read live, the new one counted as taken as it closed).
            property var existing: []
            Component.onCompleted: existing = grid.folders()
            readonly property bool taken: existing.indexOf(name) >= 0
            canAccept: !taken
            onAccepted: store.makeFolder(target, dragged, name) // qmllint disable unqualified
            Column {
                width: parent.width
                DialogHeader { acceptText: qsTr("Create") }
                TextField {
                    id: field
                    width: parent.width
                    focus: true
                    placeholderText: qsTr("Folder")
                    label: ask.taken ? qsTr("A folder has this name already") : qsTr("Folder name")
                    errorHighlight: ask.taken
                    EnterKey.enabled: !ask.taken
                    EnterKey.iconSource: "image://theme/icon-m-enter-accept"
                    EnterKey.onClicked: ask.accept()
                }
            }
        }
    }
    function icon(url) { store.dials; var f = store.dialThumb(url); return f !== "" ? "file://" + f : "" } // qmllint disable unqualified

    Repeater {
        model: grid.items

        BackgroundItem {
            id: dial
            readonly property bool isFolder: !!modelData.urls
            readonly property string kept: modelData.url ? grid.icon(modelData.url) : ""
            property color tint: "transparent"
            readonly property int tileIndex: index
            readonly property bool held: grid.lifted === index
            property point p0
            property real dx
            property real dy
            z: held ? 10 : 0
            // Lifted, or where it would go in (a folder, or the back tile): grown, as Jolla's
            // launcher shows both (LauncherGrid.qml: 1.3).
            readonly property bool target: grid.over === index && (grid.into || !!modelData.back)
            scale: held || target ? 1.3 : 1
            Behavior on scale { NumberAnimation { duration: 120 } }
            transform: Translate { x: dial.dx; y: dial.dy } // under the finger (Qt scales the dial, not this offset)
            width: grid.tile
            height: disc.height + label.height + 2 * Theme.paddingSmall
            highlightedColor: "transparent"
            onClicked: modelData.back ? grid.folder = "" : isFolder ? grid.folder = modelData.name : grid.open(modelData.url)
            // The finger in the grid's frame, which stays still (the dial's own moves with it).
            onPressed: function (m) { p0 = mapToItem(grid, m.x, m.y) }
            onPressAndHold: if (!modelData.back) { grid.lifted = index; grid.over = -1; preventStealing = true }
            onPositionChanged: function (m) {
                if (!held) return
                var c = mapToItem(grid, m.x, m.y)
                dx = c.x - p0.x
                dy = c.y - p0.y
                grid.aim(c.x, c.y, dial)
            }
            onReleased: let_go(true)
            onCanceled: let_go(false)
            function let_go(released) {
                if (!held) return
                var moved = Math.abs(dx) > Theme.startDragDistance || Math.abs(dy) > Theme.startDragDistance
                var from = index, to = grid.over, inside = grid.into, behind = grid.after
                grid.lifted = grid.over = -1
                dx = dy = 0
                preventStealing = false
                if (!released) return
                if (moved) Qt.callLater(grid.drop, from, to, inside, behind)
                else if (modelData.url) grid.hold(modelData.url, modelData.name, modelData.folder)
            }

            Rectangle {
                id: disc
                anchors.horizontalCenter: parent.horizontalCenter
                y: Theme.paddingSmall
                width: Math.min(Theme.iconSizeLauncher, grid.tile); height: width
                radius: width / 2
                // Lifted: opaque, over the others (the dial grows as Jolla's launcher icons do).
                color: dial.held ? (dial.tint.a > 0 ? dial.tint : pageStack.palette.highlightBackgroundColor)
                     : dial.tint.a > 0 ? Theme.rgba(dial.tint, 0.35)
                                       : Theme.rgba(pageStack.palette.highlightBackgroundColor, Theme.highlightBackgroundOpacity)
                border.width: dial.highlighted ? Math.round(Theme.pixelRatio * 2) : 0
                border.color: pageStack.palette.highlightColor

                // A dial: its icon, kept as its page loaded (WebTab; the engine's own store gives
                // an empty picture for a page not open, no error: not used).
                Image {
                    id: icon
                    anchors.centerIn: parent
                    width: parent.width / 2; height: width
                    sourceSize: Qt.size(width, height)
                    source: dial.kept
                    cache: false
                    smooth: true
                    visible: status === Image.Ready
                    // Its colour, as WebTab takes the site's (Store::dominant()).
                    onStatusChanged: if (status === Image.Ready) grabToImage(function (r) {
                        var c = store.dominant(r.image) // qmllint disable unqualified
                        if (c === "") return
                        c = Qt.lighter(c, 1.0)
                        if (c.hslSaturation >= 0.12) dial.tint = Qt.hsla(Math.max(c.hslHue, 0), Math.min(c.hslSaturation, 0.75), 0.38, 1)
                    })
                }
                // A folder: its first four icons (or letters), two by two.
                Grid {
                    anchors.centerIn: parent
                    visible: dial.isFolder
                    columns: 2
                    spacing: Theme.paddingSmall / 2
                    Repeater {
                        model: dial.isFolder ? modelData.urls.slice(0, 4) : []
                        Item {
                            width: disc.width / 4; height: width
                            Image {
                                id: small
                                anchors.fill: parent
                                sourceSize: Qt.size(width, height)
                                source: grid.icon(modelData)
                                cache: false
                                smooth: true
                            }
                            Label {
                                anchors.centerIn: parent
                                visible: small.status !== Image.Ready
                                text: modelData.replace(/^\w+:\/\/(www\.)?/, "").charAt(0).toUpperCase()
                                font.pixelSize: Theme.fontSizeTiny
                                color: pageStack.palette.highlightColor
                            }
                        }
                    }
                }
                Icon {
                    anchors.centerIn: parent
                    visible: !!modelData.back
                    source: "image://theme/icon-m-back"
                }
                Label {
                    anchors.centerIn: parent
                    visible: !icon.visible && !dial.isFolder && !modelData.back
                    text: modelData.name.charAt(0).toUpperCase()
                    font.pixelSize: Theme.fontSizeLarge
                    color: pageStack.palette.highlightColor
                }
            }
            Rectangle { // where a held tile lands: at this edge
                visible: grid.over === index && !grid.into && !modelData.back
                x: grid.after ? parent.width + (grid.spacing - width) / 2 : -(grid.spacing + width) / 2
                y: disc.y
                width: Math.round(Theme.pixelRatio * 3); height: disc.height
                radius: width / 2
                color: pageStack.palette.highlightColor
            }
            Label {
                id: label
                anchors { top: disc.bottom; topMargin: Theme.paddingSmall }
                width: parent.width
                horizontalAlignment: implicitWidth > width ? Text.AlignLeft : Text.AlignHCenter
                text: modelData.name
                truncationMode: TruncationMode.Fade
                font.pixelSize: Theme.fontSizeTiny
                font.bold: dial.isFolder || !!modelData.back
                color: dial.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
            }
        }
    }
}
