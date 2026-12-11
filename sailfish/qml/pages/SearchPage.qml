import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// The search engines (Falkon's search_engines table): a tap makes one the default, a long
// press edits or removes it; the shortcut picks one in the address field ("w kyoto").
Page {
    id: page

    allowedOrientations: Orientation.All

    SilicaListView {
        anchors.fill: parent
        header: PageHeader { title: qsTr("Search engines") }
        model: store.engines

        PullDownMenu {
            MenuItem { text: qsTr("Add engine"); onClicked: pageStack.push(editor) }
        }

        delegate: ListItem {
            id: item
            readonly property bool chosen: modelData.name === store.settings.engine
            contentHeight: Theme.itemSizeMedium
            onClicked: store.set("engine", modelData.name)
            menu: ContextMenu {
                MenuItem {
                    text: qsTr("Edit")
                    onClicked: pageStack.push(editor, { old: modelData.name, name: modelData.name, url: modelData.url, shortcut: modelData.shortcut, suggestions: modelData.suggestionsUrl || "" })
                }
                MenuItem {
                    text: qsTr("Remove")
                    visible: store.engines.length > 1
                    onClicked: { var n = modelData.name; item.remorseDelete(function () { store.removeEngine(n) }) }
                }
            }
            Column {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                anchors.verticalCenter: parent.verticalCenter
                Label {
                    width: parent.width
                    truncationMode: TruncationMode.Fade
                    text: modelData.name + (modelData.shortcut ? "  ·  " + modelData.shortcut : "")
                    color: item.chosen || item.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                }
                Label {
                    width: parent.width
                    truncationMode: TruncationMode.Fade
                    text: modelData.url
                    font.pixelSize: Theme.fontSizeExtraSmall
                    color: item.chosen || item.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                }
            }
        }
        VerticalScrollDecorator {}
    }

    Component {
        id: editor
        Dialog {
            property string old
            property alias name: nameField.text
            property alias url: urlField.text
            property alias shortcut: shortcutField.text
            property alias suggestions: suggestionsField.text

            canAccept: name.trim() !== "" && url.indexOf("%s") >= 0
            onAccepted: store.saveEngine(old, name, url, shortcut, suggestions)

            Column {
                width: parent.width
                DialogHeader { title: old === "" ? qsTr("Add engine") : qsTr("Edit engine") }
                TextField { id: nameField; width: parent.width; label: qsTr("Name"); placeholderText: label }
                TextField {
                    id: urlField
                    width: parent.width
                    label: qsTr("URL, %s for the words")
                    placeholderText: "https://example.org/search?q=%s"
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
                TextField {
                    id: suggestionsField
                    width: parent.width
                    label: qsTr("Suggestions URL, %s for the words (optional)")
                    placeholderText: label
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
                TextField {
                    id: shortcutField
                    width: parent.width
                    label: qsTr("Shortcut")
                    placeholderText: label
                    inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
            }
        }
    }
}
