import QtQuick 6.4
import Sailfish.Silica 1.0

// A sheet over the page's foot: an optional message, then rows (text, action, an optional
// icon before the text). A tap
// outside, or Back, closes it. open(message, rows, footer): footer is a row of icon buttons
// ({icon, action, highlighted}) over the rows, as the menu's; a row highlighted: on; a row's
// buttons ({icon, action}) at its end act and leave the sheet open; a row with checked: a switch
// (Silica's light) at its end, as Jolla's browser menu; value: shown before its buttons; gap: a
// space above it (a new group).
Item {
    id: sheet

    property bool opened
    property string message
    property var rows: []
    property var footer: []
    property Item under // the page under the sheet, blurred on its glass
    signal closed

    function open(msg, list, icons) {
        message = msg || ""
        rows = list || []
        footer = icons || []
        rowsView.contentY = 0 // from its top again
        opened = true
    }
    function close() {
        if (!opened) return
        opened = false
        closed()
    }

    anchors.fill: parent
    visible: opened || panel.y < height
    z: 100

    MouseArea {
        anchors.fill: parent
        enabled: sheet.opened
        onClicked: sheet.close()
    }
    Rectangle {
        anchors.fill: parent
        color: "black"
        opacity: sheet.opened ? 0.4 : 0
        Behavior on opacity { FadeAnimation {} }
    }

    Rectangle {
        id: panel
        // In landscape, the right half (as a side sheet), the page left in view.
        width: sheet.width > sheet.height ? parent.width / 2 : parent.width
        x: parent.width - width
        // Taller than the screen (the menu in landscape): up to a row under its top, the rows scroll.
        height: Math.min(column.height + Theme.paddingLarge, sheet.height - Theme.itemSizeSmall)
        y: sheet.opened ? parent.height - height : parent.height
        Behavior on y { enabled: !swipe.active; NumberAnimation { duration: 200; easing.type: Easing.OutQuad } }
        color: "transparent"
        Glass { source: sheet.under; tone: light ? 0.6 : 0.65 }
        MouseArea { anchors.fill: parent } // a tap on the sheet stays there
        // A swipe down takes it along and, past a quarter of its height, closes it; a handler, so
        // it sees the touch the rows take, and takes it over once the finger moves. Rows that
        // scroll take the swipe instead, and close it pulled down past their top.
        DragHandler {
            id: swipe
            target: null
            xAxis.enabled: false
            enabled: !rowsView.interactive
            onActiveTranslationChanged: if (active) panel.y = sheet.height - panel.height + Math.max(0, activeTranslation.y)
            onActiveChanged: if (!active) {
                if (panel.y > sheet.height - panel.height * 0.75) sheet.close()
                panel.y = Qt.binding(function () { return sheet.opened ? sheet.height - panel.height : sheet.height })
            }
        }

        SilicaFlickable {
            id: rowsView
            anchors.fill: parent
            contentHeight: column.height + Theme.paddingLarge
            interactive: contentHeight > height
            boundsBehavior: Flickable.DragOverBounds // Silica stops at the ends: then onDragEnded never closed it
            clip: interactive
            onDragEnded: if (verticalOvershoot < -Theme.itemSizeSmall / 2) sheet.close() // pulled down past the top
            VerticalScrollDecorator {}

            Column {
                id: column
                width: parent.width
                y: Theme.paddingMedium

                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    visible: sheet.message !== ""
                    text: sheet.message
                    wrapMode: Text.Wrap
                    color: pageStack.palette.highlightColor
                    bottomPadding: Theme.paddingLarge
                    topPadding: Theme.paddingMedium
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: sheet.footer.length > 0
                    Repeater {
                        model: sheet.footer
                        IconButton {
                            width: column.width / Math.max(1, sheet.footer.length)
                            icon.source: modelData.icon
                            highlighted: !!modelData.highlighted
                            enabled: modelData.enabled !== false
                            onClicked: { modelData.action(); sheet.close() }
                        }
                    }
                }
                Repeater {
                    model: sheet.rows
                    Column {
                        width: column.width
                        Item { width: 1; height: modelData.gap ? Theme.paddingMedium : 0 }
                        BackgroundItem {
                            width: column.width
                            enabled: modelData.enabled !== false
                            opacity: enabled ? 1 : Theme.opacityLow
                            onClicked: if (modelData.action) { modelData.action(); sheet.close() }
                            Switch {
                                id: rowSwitch
                                visible: modelData.checked !== undefined
                                anchors { right: parent.right; rightMargin: Theme.paddingMedium; verticalCenter: parent.verticalCenter }
                                checked: !!modelData.checked
                                automaticCheck: false
                                highlighted: parent.highlighted
                                onClicked: { modelData.action(); sheet.close() }
                            }
                            Icon {
                                id: rowIcon
                                x: Theme.horizontalPageMargin
                                anchors.verticalCenter: parent.verticalCenter
                                visible: !!modelData.icon
                                source: modelData.icon || ""
                                color: parent.highlighted || modelData.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                            }
                            Label {
                                x: rowIcon.visible ? rowIcon.x + rowIcon.width + Theme.paddingLarge : Theme.horizontalPageMargin
                                anchors.verticalCenter: parent.verticalCenter
                                width: (rowValue.visible ? rowValue.x - Theme.paddingMedium : rowSwitch.visible ? rowSwitch.x
                                        : rowButtons.width > 0 ? rowButtons.x : parent.width - Theme.horizontalPageMargin) - x
                                text: modelData.text
                                truncationMode: TruncationMode.Fade
                                color: parent.highlighted || modelData.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                            }
                            Label {
                                id: rowValue
                                visible: !!modelData.value
                                anchors { right: rowButtons.width > 0 ? rowButtons.left : parent.right; rightMargin: Theme.paddingMedium; verticalCenter: parent.verticalCenter }
                                text: modelData.value || ""
                                color: pageStack.palette.highlightColor
                            }
                            Row {
                                id: rowButtons
                                anchors { right: parent.right; rightMargin: Theme.paddingMedium; verticalCenter: parent.verticalCenter }
                                Repeater {
                                    model: modelData.buttons || []
                                    IconButton {
                                        icon.source: modelData.icon
                                        enabled: modelData.enabled !== false
                                        onClicked: modelData.action()
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
