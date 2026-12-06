import QtQuick 6.4
import Sailfish.Silica 1.0

// qmllint disable unqualified
// AdBlock, as Falkon's dialog: the subscribed lists (a tap turns one on or off, a long press
// removes it) and the sites left alone (Falkon's "Disable on this site").
Page {
    id: page

    readonly property var lists: store.settings.adblockLists
    readonly property var allowed: store.settings.adblockAllowed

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
                    description: modelData.url
                    checked: modelData.on
                    automaticCheck: false
                    onClicked: page.setList(index, function (l) { l.on = !l.on })
                    onPressAndHold: {
                        var i = index
                        remorse.execute(qsTr("Removing %1").arg(modelData.title), function () { page.setList(i) })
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
