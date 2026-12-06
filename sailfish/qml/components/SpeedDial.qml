import QtQuick 6.4
import Sailfish.Silica 1.0

// The Speed Dial (startpage.json, as the desktop's startpage plugin keeps it): the sites' icons,
// 4 across, each on a disc of its colour (the icon's own, as the site's colour: WebTab), the
// name under it; no icon yet: its first letter. A folder ("[Folder] Name" titles) is one disc
// with its first four icons; a tap opens it, its first tile leads back. The top level in the
// desktop's order ("f:Folder", "u:url"), the rest after.
Grid {
    id: grid

    signal open(string url)
    signal hold(string url, string name, string folder)
    property string folder // the folder open, "" for the top level

    readonly property int across: 4
    readonly property real tile: (width - (across - 1) * spacing) / across
    columns: across
    spacing: Theme.paddingMedium

    // A title's folder and name, as the startpage plugin's split(): a title it wrote starts
    // with an invisible mark; one from before counts when its folder is in the order.
    readonly property string mark: "⁣"
    function split(title) {
        var marked = title.indexOf(mark + "[") === 0
        var t = marked ? title.slice(1) : title
        var end = t.indexOf("]")
        if (t.charAt(0) === "[" && end > 0) {
            var f = t.slice(1, end).trim()
            if (marked || store.dialOrder.indexOf("f:" + f) >= 0) return { folder: f, name: t.slice(end + 1).trim() } // qmllint disable unqualified
        }
        return { folder: "", name: title }
    }
    // The tiles: {url, name, folder} for a dial; {name, urls} for a folder; {back, name} first in one.
    readonly property var items: {
        var dials = store.dials.map(function (d) { var s = split(d.title); return { url: d.url, name: s.name, folder: s.folder } }) // qmllint disable unqualified
        if (folder !== "")
            return [{ back: true, name: folder }].concat(dials.filter(function (d) { return d.folder === folder }))
        var out = [], seen = {}
        function add(key) {
            if (seen[key]) return
            seen[key] = true
            if (key.indexOf("f:") === 0) {
                var f = key.slice(2), urls = dials.filter(function (d) { return d.folder === f }).map(function (d) { return d.url })
                if (urls.length > 0) out.push({ name: f, urls: urls })
            } else {
                var d = dials.find(function (x) { return "u:" + x.url === key && x.folder === "" })
                if (d) out.push(d)
            }
        }
        store.dialOrder.forEach(add) // qmllint disable unqualified
        dials.forEach(function (d) { add(d.folder !== "" ? "f:" + d.folder : "u:" + d.url) })
        return out
    }
    function icon(url) { store.dials; var f = store.dialThumb(url); return f !== "" ? "file://" + f : "" } // qmllint disable unqualified

    Repeater {
        model: grid.items

        BackgroundItem {
            id: dial
            readonly property bool isFolder: !!modelData.urls
            readonly property string kept: modelData.url ? grid.icon(modelData.url) : ""
            property color tint: "transparent"
            width: grid.tile
            height: disc.height + label.height + 2 * Theme.paddingSmall
            highlightedColor: "transparent"
            onClicked: modelData.back ? grid.folder = "" : isFolder ? grid.folder = modelData.name : grid.open(modelData.url)
            onPressAndHold: if (modelData.url) grid.hold(modelData.url, modelData.name, modelData.folder)

            Rectangle {
                id: disc
                anchors.horizontalCenter: parent.horizontalCenter
                y: Theme.paddingSmall
                width: Math.min(Theme.iconSizeLauncher, grid.tile); height: width
                radius: width / 2
                color: dial.tint.a > 0 ? Theme.rgba(dial.tint, 0.35)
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
            Label {
                id: label
                anchors { top: disc.bottom; topMargin: Theme.paddingSmall }
                width: parent.width
                horizontalAlignment: implicitWidth > width ? Text.AlignLeft : Text.AlignHCenter
                text: modelData.name
                truncationMode: TruncationMode.Fade
                font.pixelSize: Theme.fontSizeTiny
                font.bold: dial.isFolder || !!modelData.back
                color: dial.highlighted ? pageStack.palette.highlightColor : Theme.secondaryColor
            }
        }
    }
}
