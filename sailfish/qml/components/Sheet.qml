import QtQuick 6.4
import Sailfish.Silica 1.0

// A sheet over the page's foot: an optional message, then rows (text, action, an optional
// icon before the text). A tap
// outside, or Back, closes it. open(message, rows, footer, how): footer is a row of icon buttons
// ({icon, action, highlighted}) under the rows and a line, as the menu's; how: { at: the row to
// have in view, keep: stay where it is scrolled, ask: a question }. A row highlighted: on; a row's
// buttons ({icon, action}) at its end act and leave the sheet open; a row with checked: a switch
// (Silica's light) at its end, as Jolla's browser menu; value: shown before its buttons; gap: a
// space above it (a new group); wrap: its whole text, on several lines; heading: a group's name.
Item {
    id: sheet

    property bool opened
    property string message
    property var rows: []
    property var footer: []
    property Item under // the page under the sheet, blurred on its glass
    property real cutout // the camera's notch at the sheet's right, kept clear (landscape)
    signal closed

    Timer { id: settle }

    function open(msg, items, icons, how) {
        var old = list.contentY
        message = msg || ""
        rows = items || []
        footer = icons || []
        list.forceLayout()
        if (how && how.keep) list.contentY = Math.max(list.originY, Math.min(old, list.originY + list.contentHeight - list.height))
        else if (how && how.at > 0) list.positionViewAtIndex(how.at, ListView.Center)
        else list.positionViewAtBeginning() // from its top again
        // New rows under the finger: a tap already on its way chooses none of them.
        if (!opened || !(how && how.keep)) { settle.interval = how && how.ask ? 500 : 300; settle.restart() }
        opened = true
    }
    function close() {
        if (!opened) return
        opened = false
        closed()
    }

    anchors.fill: parent
    visible: opened || panel.lift > 0
    z: 100

    MouseArea {
        anchors.fill: parent
        enabled: sheet.opened
        onClicked: if (!settle.running) sheet.close() // it may be meant for the page, as the sheet rises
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
        height: Math.min(list.contentHeight + foot.height + Theme.paddingLarge, sheet.height - Theme.itemSizeSmall)
        // On the page's foot, which rides on the keyboard: only its own rise is animated, else a
        // closed sheet lags behind the foot, in view, as the keyboard leaves.
        property real lift: sheet.opened ? height : 0
        property real pull // the finger's, down
        y: sheet.height - lift + pull
        Behavior on lift { NumberAnimation { duration: 200; easing.type: Easing.OutQuad } }
        Behavior on pull { enabled: !swipe.active; NumberAnimation { duration: 200; easing.type: Easing.OutQuad } }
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
            enabled: !list.interactive
            onActiveTranslationChanged: if (active) panel.pull = Math.max(0, activeTranslation.y)
            onActiveChanged: if (!active) {
                if (panel.pull > panel.height / 4) sheet.close()
                panel.pull = 0
            }
        }

        SilicaListView { // a list, so a site's 250 countries make only the rows in view
            id: list
            anchors { left: parent.left; right: parent.right; rightMargin: sheet.cutout; top: parent.top; bottom: foot.top }
            interactive: contentHeight > height
            boundsBehavior: Flickable.DragOverBounds // Silica stops at the ends: then onDragEnded never closed it
            clip: interactive
            currentIndex: -1
            onDragEnded: if (verticalOvershoot < -Theme.itemSizeSmall / 2) sheet.close() // pulled down past the top
            VerticalScrollDecorator {}

            header: Column {
                width: list.width
                topPadding: Theme.paddingMedium
                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    visible: sheet.message !== ""
                    text: sheet.message
                    textFormat: Text.PlainText // a site's words
                    wrapMode: Text.Wrap
                    color: pageStack.palette.highlightColor
                    bottomPadding: Theme.paddingLarge
                    topPadding: Theme.paddingMedium
                }
            }
            model: sheet.rows
            delegate: Column {
                width: list.width
                Item { width: 1; height: modelData.gap ? Theme.paddingMedium : 0 }
                BackgroundItem {
                    width: parent.width
                    height: Math.max(Theme.itemSizeSmall, rowText.height + 2 * Theme.paddingMedium)
                    enabled: modelData.enabled !== false && !modelData.heading
                    opacity: enabled || modelData.heading ? 1 : Theme.opacityLow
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
                        id: rowText
                        x: rowIcon.visible ? rowIcon.x + rowIcon.width + Theme.paddingLarge : Theme.horizontalPageMargin
                        anchors.verticalCenter: parent.verticalCenter
                        width: (rowValue.visible ? rowValue.x - Theme.paddingMedium : rowSwitch.visible ? rowSwitch.x
                                : rowButtons.width > 0 ? rowButtons.x : parent.width - Theme.horizontalPageMargin) - x
                        text: modelData.text
                        textFormat: Text.PlainText
                        wrapMode: modelData.wrap ? Text.Wrap : Text.NoWrap
                        truncationMode: modelData.wrap ? TruncationMode.None : TruncationMode.Fade
                        font.pixelSize: modelData.heading ? Theme.fontSizeSmall : Theme.fontSizeMedium
                        color: modelData.heading ? pageStack.palette.secondaryHighlightColor
                             : parent.highlighted || modelData.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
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

        // The quick actions, under the thumb: they stay as the rows scroll.
        Column {
            id: foot
            anchors { left: parent.left; right: parent.right; rightMargin: sheet.cutout; bottom: parent.bottom; bottomMargin: Theme.paddingLarge }
            Item { width: 1; height: Theme.paddingMedium; visible: quick.visible }
            Separator {
                visible: quick.visible
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                color: pageStack.palette.highlightColor
                horizontalAlignment: Qt.AlignHCenter
            }
            Item { width: 1; height: Theme.paddingMedium; visible: quick.visible }
            Row {
                id: quick
                visible: sheet.footer.length > 0
                Repeater {
                    model: sheet.footer
                    IconButton {
                        width: foot.width / Math.max(1, sheet.footer.length)
                        icon.source: modelData.icon
                        highlighted: down || !!modelData.highlighted
                        enabled: modelData.enabled !== false
                        onClicked: { modelData.action(); sheet.close() }
                    }
                }
            }
        }
        // The second tap of a double one, on the button the sheet came over, does nothing.
        MouseArea { anchors.fill: parent; enabled: settle.running }
    }
}
