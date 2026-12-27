import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// One folder of Falkon's bookmarks (ref: the folder's id, Store::bookmarkRef; "" the three roots: Toolbar,
// Menu, Unsorted). A tap opens a page or a folder; a long press edits, moves or removes; pull
// down: a new folder here.
Page {
    id: page

    property string ref
    property var items: store.bookmarkFolder(ref)

    function reload() { items = store.bookmarkFolder(ref) }

    allowedOrientations: Orientation.All

    Connections {
        target: store
        function onBookmarksChanged() { page.reload() }
    }

    SilicaListView {
        id: list
        anchors.fill: parent
        model: page.items
        header: PageHeader {
            title: page.ref === "" ? qsTr("Bookmarks") : store.bookmarkTitle(page.ref)
        }

        // In a folder: a new folder there. At the top: the bookmarks in and out as an HTML file
        // (the browsers' common format, as Falkon's Bookmarks Manager), the Speed Dial with them.
        PullDownMenu {
            MenuItem {
                visible: page.ref !== ""
                text: qsTr("New folder")
                onClicked: pageStack.push(editor, { title: "", url: "", folder: true })
            }
            MenuItem {
                visible: page.ref === ""
                text: qsTr("Export to Downloads")
                onClicked: {
                    var path = store.exportBookmarks()
                    app.notice(path !== "" ? qsTr("Saved as %1").arg(path.replace(/^.*\//, "")) : qsTr("The bookmarks could not be saved"), true)
                }
            }
            MenuItem {
                visible: page.ref === ""
                text: qsTr("Import from a file")
                onClicked: {
                    var picker = pageStack.push(Qt.createQmlObject("import QtQuick; import Sailfish.Pickers 1.0; Component { FilePickerPage { nameFilters: ['*.html', '*.htm'] } }", page))
                    picker.selectedContentPropertiesChanged.connect(function () {
                        var path = picker.selectedContentProperties.filePath
                        app.notice(store.importBookmarks(path) ? qsTr("Imported into Unsorted bookmarks") : qsTr("No bookmarks found in this file"), true)
                    })
                }
            }
        }

        ViewPlaceholder {
            enabled: list.count === 0
            text: qsTr("No bookmarks here")
            hintText: qsTr("The ★ in the menu keeps a page")
        }

        delegate: ListItem {
            id: item
            visible: !modelData.separator
            contentHeight: modelData.separator ? 0 : Theme.itemSizeMedium
            onClicked: {
                if (modelData.folder) pageStack.push(Qt.resolvedUrl("BookmarksPage.qml"), { ref: modelData.ref })
                else { app.browser.load(modelData.url); pageStack.pop(pageStack.find(function (p) { return p === app.browser })) }
            }
            menu: page.ref === "" ? null : itemMenu
            Component {
                id: itemMenu
                ContextMenu {
                    MenuItem {
                        text: qsTr("Edit")
                        onClicked: pageStack.push(editor, { target: modelData.ref, title: modelData.title, url: modelData.url, folder: modelData.folder })
                    }
                    MenuItem {
                        text: qsTr("Move")
                        onClicked: pageStack.push(folderPicker, { moving: modelData.ref })
                    }
                    MenuItem {
                        text: qsTr("Remove")
                        onClicked: { var p = modelData.ref; item.remorseDelete(function () { store.removeBookmark(p) }) }
                    }
                }
            }
            Icon {
                id: icon
                x: Theme.horizontalPageMargin
                anchors.verticalCenter: parent.verticalCenter
                source: modelData.folder ? "image://theme/icon-m-folder" : "image://theme/icon-m-favorite"
                highlighted: item.highlighted
            }
            Column {
                anchors { left: icon.right; leftMargin: Theme.paddingMedium; right: parent.right; rightMargin: Theme.horizontalPageMargin; verticalCenter: parent.verticalCenter }
                Label {
                    width: parent.width
                    text: modelData.title || modelData.url
                    truncationMode: TruncationMode.Fade
                    color: item.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                }
                Label {
                    width: parent.width
                    visible: !modelData.folder
                    text: modelData.url.replace(/^https?:\/\/(www\.)?/, "")
                    truncationMode: TruncationMode.Fade
                    font.pixelSize: Theme.fontSizeExtraSmall
                    color: item.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                }
            }
        }
        VerticalScrollDecorator {}
    }

    // Edit a bookmark or folder, or name a new folder.
    Component {
        id: editor
        Dialog {
            property string target // "" for a new folder
            property bool folder
            property alias title: titleField.text
            property alias url: urlField.text

            canAccept: title.trim() !== "" && (folder || url.trim() !== "")
            onAccepted: {
                if (target === "") store.addBookmarkFolder(page.ref, title)
                else store.editBookmark(target, title, url)
            }
            Column {
                width: parent.width
                DialogHeader { title: folder ? (target === "" ? qsTr("New folder") : qsTr("Edit folder")) : qsTr("Edit bookmark") }
                TextField { id: titleField; width: parent.width; label: qsTr("Name"); placeholderText: label }
                TextField {
                    id: urlField
                    width: parent.width
                    visible: !folder
                    label: qsTr("Address")
                    placeholderText: label
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
            }
        }
    }

    // Move: the folders, as a tree to tap (each indented by its depth).
    Component {
        id: folderPicker
        Page {
            property string moving
            readonly property var folders: {
                var out = []
                function walk(p, depth) {
                    store.bookmarkFolder(p).forEach(function (b) {
                        if (b.folder && b.ref !== moving) { out.push({ ref: b.ref, title: b.title, depth: depth }); walk(b.ref, depth + 1) }
                    })
                }
                walk("", 0)
                return out
            }
            SilicaListView {
                anchors.fill: parent
                header: PageHeader { title: qsTr("Move to") }
                model: folders
                delegate: BackgroundItem {
                    onClicked: { store.moveBookmark(moving, modelData.ref); pageStack.pop() }
                    Label {
                        x: Theme.horizontalPageMargin + modelData.depth * Theme.paddingLarge
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.title
                        color: parent.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                }
            }
        }
    }
}
