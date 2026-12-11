import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// The history (Falkon's), newest first, each with its day and hour; the field at the top finds
// pages by the words of their address or title. A tap opens the page, a long press removes it;
// pull down: clear it all.
Page {
    id: page

    property string filter
    property var items: []
    function reload() { store.findHistory(filter, 500) } // off the screen's thread
    Connections {
        target: store
        function onHistoryFound(text, rows) { if (text === page.filter) page.items = rows }
    }
    Timer { id: lookup; interval: 150; onTriggered: page.reload() }
    // Filled in place, no row current (else the first took the field's focus: see Address).
    ListModel { id: rows }
    onItemsChanged: {
        rows.clear()
        items.forEach(function (h) { rows.append({ url: h.url, title: h.title || "", when: h.when || "" }) })
    }
    Component.onCompleted: { list.currentIndex = -1; reload() }

    allowedOrientations: Orientation.All

    SilicaListView {
        id: list
        anchors.fill: parent
        model: rows
        header: Column {
            width: list.width
            PageHeader { title: qsTr("History") }
            SearchField {
                width: parent.width
                placeholderText: qsTr("Search history")
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                onTextChanged: { page.filter = text; lookup.restart() }
            }
        }

        PullDownMenu {
            MenuItem {
                text: qsTr("Clear history")
                onClicked: remorse.execute(qsTr("Clearing history"), function () {
                    store.clearHistory()
                    page.items = []
                })
            }
        }

        ViewPlaceholder {
            enabled: list.count === 0
            text: qsTr("No history yet")
        }

        delegate: ListItem {
            id: item
            contentHeight: Theme.itemSizeMedium
            onClicked: { app.browser.load(model.url); pageStack.pop() }
            menu: ContextMenu {
                MenuItem {
                    text: qsTr("Remove")
                    onClicked: { var u = model.url; item.remorseDelete(function () { store.removeHistory(u); page.reload() }) }
                }
            }
            Column {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                anchors.verticalCenter: parent.verticalCenter
                Label {
                    width: parent.width
                    text: model.title || model.url
                    truncationMode: TruncationMode.Fade
                    color: item.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                }
                Label {
                    width: parent.width
                    text: model.when + " · " + model.url.replace(/^https?:\/\/(www\.)?/, "")
                    truncationMode: TruncationMode.Fade
                    font.pixelSize: Theme.fontSizeExtraSmall
                    color: item.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                }
            }
        }
        VerticalScrollDecorator {}
    }

    RemorsePopup { id: remorse }
}
