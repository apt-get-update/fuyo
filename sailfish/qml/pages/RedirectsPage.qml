import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// Redirects, as the desktop's redirect plugin: sites that open elsewhere before any request
// leaves (YouTube on Invidious at first). A tap turns one on or off, a long press edits or
// removes it. Kept as the desktop's text (the redirects setting): one line each,
// "youtube.com youtu.be = https://yewtu.be", "# " before one that is off.
Page {
    id: page

    // Every line; the rules among them {hosts, site, on}, the other lines kept as they are.
    readonly property var lines: store.settings.redirects.split("\n").map(function (line) {
        var m = line.match(/^\s*(#\s*)?([^=#]+?)\s*=\s*(\S+)\s*$/)
        return m ? { hosts: m[2], site: m[3], on: !m[1] } : { raw: line }
    })
    readonly property var rules: lines.filter(function (l) { return l.raw === undefined })

    // rules[i] changed (change(rule)), removed (no change), or a new one at the end (i < 0).
    function save(i, change, rule) {
        var n = -1
        var out = lines.map(function (l) {
            if (l.raw !== undefined) return l
            var r = { hosts: l.hosts, site: l.site, on: l.on }
            if (++n === i) { if (!change) return null; change(r) }
            return r
        }).filter(function (l) { return l !== null })
        if (rule) out.push(rule)
        store.set("redirects", out.map(function (l) {
            return l.raw !== undefined ? l.raw : (l.on ? "" : "# ") + l.hosts + " = " + l.site
        }).join("\n").trim())
    }

    allowedOrientations: Orientation.All

    SilicaListView {
        anchors.fill: parent
        model: page.rules
        header: PageHeader { title: qsTr("Redirects") }

        PullDownMenu {
            MenuItem { text: qsTr("Add redirect"); onClicked: pageStack.push(editor, { index: -1 }) }
        }
        ViewPlaceholder {
            enabled: page.rules.length === 0
            text: qsTr("No redirect")
            hintText: qsTr("Pull down to send a site elsewhere, as YouTube to Invidious")
        }

        delegate: ListItem {
            id: item
            contentHeight: Theme.itemSizeMedium
            onClicked: page.save(index, function (r) { r.on = !r.on })
            menu: ContextMenu {
                MenuItem {
                    text: qsTr("Edit")
                    onClicked: pageStack.push(editor, { index: index, hosts: modelData.hosts, site: modelData.site })
                }
                MenuItem {
                    text: qsTr("Remove")
                    onClicked: { var i = index; item.remorseDelete(function () { page.save(i) }) }
                }
            }
            Column {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                anchors.verticalCenter: parent.verticalCenter
                opacity: modelData.on ? 1 : Theme.opacityLow
                Label {
                    width: parent.width
                    text: modelData.hosts
                    truncationMode: TruncationMode.Fade
                    color: item.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                }
                Label {
                    width: parent.width
                    text: (modelData.on ? "→ " : qsTr("Off") + " · ") + modelData.site.replace(/^https:\/\//, "")
                    truncationMode: TruncationMode.Fade
                    font.pixelSize: Theme.fontSizeExtraSmall
                    color: item.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                }
            }
        }
        VerticalScrollDecorator {}
    }

    Component {
        id: editor
        Dialog {
            property int index
            property string hosts
            property string site
            readonly property string newHosts: hostsField.text.toLowerCase().split(/[\s,]+/).map(function (h) {
                return h.replace(/^\w+:\/\//, "").replace(/[\/:?#].*$/, "")
            }).filter(function (h) { return h.indexOf(".") > 0 }).join(" ")
            readonly property string newSite: siteField.text.trim()
            canAccept: newHosts !== "" && newSite.indexOf(".") > 0
            onAccepted: {
                var s = newSite.indexOf("://") > 0 ? newSite : "https://" + newSite
                var h = newHosts
                if (index < 0) page.save(-1, null, { hosts: h, site: s, on: true })
                else page.save(index, function (r) { r.hosts = h; r.site = s })
            }
            Column {
                width: parent.width
                DialogHeader { title: index < 0 ? qsTr("Add redirect") : qsTr("Edit redirect") }
                TextField {
                    id: hostsField
                    width: parent.width
                    text: hosts
                    label: qsTr("Sites, with their subdomains")
                    placeholderText: "youtube.com youtu.be"
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                    EnterKey.iconSource: "image://theme/icon-m-enter-next"
                    EnterKey.onClicked: siteField.focus = true
                }
                TextField {
                    id: siteField
                    width: parent.width
                    text: site
                    label: qsTr("Opens on")
                    placeholderText: "https://yewtu.be"
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
            }
        }
    }
}
