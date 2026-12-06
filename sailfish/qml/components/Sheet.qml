import QtQuick 6.4
import Sailfish.Silica 1.0

// A sheet over the page's foot: an optional message, then rows (text, action, an optional
// icon before the text). A tap
// outside, or Back, closes it. open(message, rows, footer): footer is a row of icon buttons
// ({icon, action, highlighted}) over the rows, as the menu's.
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
        width: parent.width
        height: column.height + Theme.paddingLarge
        y: sheet.opened ? parent.height - height : parent.height
        Behavior on y { NumberAnimation { duration: 200; easing.type: Easing.OutQuad } }
        color: "transparent"
        Glass { source: sheet.under; tone: light ? 0.6 : 0.65 }
        MouseArea { anchors.fill: parent } // a tap on the sheet stays there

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
                BackgroundItem {
                    width: column.width
                    enabled: modelData.enabled !== false
                    opacity: enabled ? 1 : Theme.opacityLow
                    onClicked: { modelData.action(); sheet.close() }
                    Icon {
                        id: rowIcon
                        x: Theme.horizontalPageMargin
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !!modelData.icon
                        source: modelData.icon || ""
                        color: parent.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                    Label {
                        x: rowIcon.visible ? rowIcon.x + rowIcon.width + Theme.paddingLarge : Theme.horizontalPageMargin
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - x - Theme.horizontalPageMargin
                        text: modelData.text
                        truncationMode: TruncationMode.Fade
                        color: parent.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                }
            }
        }
    }
}
