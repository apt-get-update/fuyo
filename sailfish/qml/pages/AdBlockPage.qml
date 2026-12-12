import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// AdBlock, as Falkon's dialog: the subscribed lists (a tap turns one on or off, a long press
// removes it), each with its state (when updated, its rules; a pull updates them all now), My rules
// (Falkon's Custom Rules, a page of text) and the sites left alone (Falkon's "Disable on this site").
Page {
    id: page

    readonly property var lists: store.settings.adblockLists
    readonly property var allowed: store.settings.adblockAllowed

    // A list's state, in one line: downloading, failed, or when updated and its rules. (Not
    // state(): that is Item's own property.)
    function listState(url, on) {
        var l = adblock.lists[url] || {}
        if (l.fetching) return qsTr("Downloading…")
        if (l.error) return qsTr("Failed: %1").arg(l.error)
        if (!l.updated) return on ? qsTr("Not downloaded") : qsTr("Off")
        var when = qsTr("Updated %1").arg(Qt.formatDate(l.updated, "dd/MM/yyyy"))
        return on && l.rules !== undefined ? qsTr("%1 · %2 rules").arg(when).arg(Number(l.rules).toLocaleString(Qt.locale(), "f", 0)) : when
    }
    function setList(i, change) {
        var all = lists.map(function (l) { return { title: l.title, url: l.url, on: l.on } })
        if (change) change(all[i]); else all.splice(i, 1)
        store.set("adblockLists", all)
    }

    allowedOrientations: Orientation.All

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        PullDownMenu {
            MenuItem { text: qsTr("Update lists"); onClicked: adblock.update() }
            MenuItem { text: qsTr("Allow a site"); onClicked: pageStack.push(siteEditor) }
            MenuItem { text: qsTr("Add list"); onClicked: pageStack.push(listEditor) }
        }

        Column {
            id: column
            width: parent.width

            PageHeader { title: qsTr("AdBlock") }
            TextSwitch {
                text: qsTr("Block ads and trackers")
                checked: store.settings.adblock
                automaticCheck: false
                onClicked: store.set("adblock", !checked)
            }

            SectionHeader { text: qsTr("Lists") }
            Repeater {
                model: page.lists
                TextSwitch {
                    text: modelData.title
                    description: page.listState(modelData.url, modelData.on) + "\n" + modelData.url
                    checked: modelData.on
                    automaticCheck: false
                    onClicked: page.setList(index, function (l) { l.on = !l.on })
                    onPressAndHold: {
                        var i = index
                        remorse.execute(qsTr("Removing %1").arg(modelData.title), function () { page.setList(i) })
                    }
                }
            }

            BackgroundItem {
                height: Theme.itemSizeMedium
                onClicked: pageStack.push(customEditor)
                Column {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    anchors.verticalCenter: parent.verticalCenter
                    Label {
                        text: qsTr("My rules")
                        color: parent.parent.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                    Label {
                        width: parent.width
                        text: qsTr("Your own, one per line, as in the lists")
                        truncationMode: TruncationMode.Fade
                        font.pixelSize: Theme.fontSizeExtraSmall
                        color: parent.parent.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                    }
                }
            }

            SectionHeader { text: qsTr("Allowed sites") }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                visible: page.allowed.length === 0
                wrapMode: Text.Wrap
                color: pageStack.palette.secondaryHighlightColor
                font.pixelSize: Theme.fontSizeSmall
                text: qsTr("None. Pull down to allow a site.")
            }
            Repeater {
                model: page.allowed
                ListItem {
                    id: site
                    menu: ContextMenu {
                        MenuItem {
                            text: qsTr("Remove")
                            onClicked: {
                                var host = modelData
                                site.remorseDelete(function () {
                                    store.set("adblockAllowed", page.allowed.filter(function (h) { return h !== host }))
                                })
                            }
                        }
                    }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        anchors.verticalCenter: parent.verticalCenter
                        truncationMode: TruncationMode.Fade
                        text: modelData
                        color: site.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                }
            }
        }
        VerticalScrollDecorator {}
    }

    RemorsePopup { id: remorse }

    Component {
        id: listEditor
        Dialog {
            canAccept: urlField.text.indexOf("://") > 0
            onAccepted: store.set("adblockLists", page.lists.concat([{ title: titleField.text.trim() || urlField.text, url: urlField.text.trim(), on: true }]))
            Column {
                width: parent.width
                DialogHeader { title: qsTr("Add list") }
                TextField { id: titleField; width: parent.width; label: qsTr("Name"); placeholderText: label }
                TextField {
                    id: urlField
                    width: parent.width
                    label: qsTr("URL of the list (Adblock Plus format)")
                    placeholderText: "https://easylist.to/…"
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
            }
        }
    }
    Component {
        id: customEditor
        Dialog {
            onAccepted: adblock.setCustomRules(rules.text.trim() + "\n")
            SilicaFlickable {
                anchors.fill: parent
                contentHeight: column.height
                Column {
                    id: column
                    width: parent.width
                    DialogHeader { title: qsTr("My rules") }
                    TextArea {
                        id: rules
                        width: parent.width
                        text: adblock.customRules()
                        label: qsTr("Adblock Plus format, :style() too; ! starts a comment")
                        placeholderText: "example.org##.banner"
                        font.family: "monospace"
                        font.pixelSize: Theme.fontSizeExtraSmall
                        inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                    }
                }
                VerticalScrollDecorator {}
            }
        }
    }
    Component {
        id: siteEditor
        Dialog {
            readonly property string host: hostField.text.trim().replace(/^\w+:\/\//, "").replace(/[\/:?#].*$/, "").replace(/^www\./, "")
            canAccept: host.indexOf(".") > 0 && page.allowed.indexOf(host) < 0
            onAccepted: store.set("adblockAllowed", page.allowed.concat([host]))
            Column {
                width: parent.width
                DialogHeader { title: qsTr("Allow a site") }
                TextField {
                    id: hostField
                    width: parent.width
                    label: qsTr("Site, as example.org")
                    placeholderText: label
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
            }
        }
    }
}
