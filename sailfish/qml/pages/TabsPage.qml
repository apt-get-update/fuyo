import QtQuick 6.4
import QtQuick.Effects
import Sailfish.Silica 1.0
import "../components"

// The tabs: cards two across, as the home screen's app covers: each its page's picture (from
// the last start for a tab not shown yet; its icon for one never shown), its title on a fade of
// its site's colour. A tap shows
// it; a swipe to the left closes it (it fades away under a ×); a long press and a drag moves it. Pull down: close
// all, reopen the last closed (Falkon's ClosedTabsManager). At the foot, under the thumb: new tab.
Page {
    id: page

    allowedOrientations: Orientation.All
    // As it comes in: a new picture of the page left, the current tab in view.
    onStatusChanged: if (status === PageStatus.Activating) {
        if (app.browser.web && !app.browser.empty) app.browser.web.picture()
        grid.positionViewAtIndex(app.current, GridView.Center)
    }

    // A tab moved: the one shown stays shown.
    function move(from, to) {
        var cur = app.current
        app.tabs.move(from, to, 1)
        app.current = cur === from ? to : from < cur && to >= cur ? cur - 1 : from > cur && to <= cur ? cur + 1 : cur
    }

    SilicaGridView {
        id: grid
        anchors { fill: parent; bottomMargin: bar.height }
        clip: true
        model: app.tabs
        // Portrait: 2 across; landscape: as many as let two rows of the same shape fit the height.
        cellWidth: width / (width > height ? Math.ceil(width * 1.35 * 2 / (height - Theme.paddingLarge)) : 2)
        cellHeight: cellWidth * 1.35
        header: Item { width: grid.width; height: Theme.paddingLarge + app.browser.notch } // the count is on the bar; clear of the notch's band

        PullDownMenu {
            MenuItem {
                text: qsTr("Close all tabs")
                onClicked: remorse.execute(qsTr("Closing all tabs"), function () {
                    while (app.tabs.count > 1) app.closeTab(app.tabs.count - 1)
                    app.closeTab(0)
                    pageStack.pop()
                })
            }
            MenuItem {
                visible: app.closed.length > 0
                text: qsTr("Reopen closed tab")
                onClicked: { app.reopenTab(); pageStack.pop() }
            }
        }

        // A moved tab: the others step aside.
        displaced: Transition { NumberAnimation { properties: "x,y"; duration: 200; easing.type: Easing.InOutQuad } }

        delegate: Item {
            id: cell
            width: grid.cellWidth
            height: grid.cellHeight
            z: area.held || area.swiping || away.running ? 10 : 0

            Item {
                id: card
                width: cell.width
                height: cell.height
                scale: area.held ? 1.05 : 1
                Behavior on scale { NumberAnimation { duration: 120 } }

                // As the home screen's app covers: the picture fills a rounded card, from its top;
                // the title over its foot, on a fade of the site's colour. (No fillMode: a grab's
                // in-memory picture is found only with the default image options.)
                Item {
                    id: shot
                    anchors { fill: parent; margins: Theme.paddingSmall }
                    clip: true
                    layer.enabled: true
                    layer.effect: MultiEffect { maskEnabled: true; maskSource: round; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
                    Image {
                        width: parent.width
                        height: implicitWidth > 0 ? width * implicitHeight / implicitWidth : 0
                        source: model.thumb
                        asynchronous: true
                    }
                    // No picture yet (a tab opened behind, never shown): its icon on its colour,
                    // else its first letter.
                    Rectangle {
                        anchors.fill: parent
                        visible: model.thumb === ""
                        color: model.color !== "" ? Theme.rgba(model.color, 0.35) : Theme.rgba(pageStack.palette.highlightBackgroundColor, 0.15)
                    }
                    Image {
                        id: icon
                        anchors.centerIn: parent
                        visible: model.thumb === "" && status === Image.Ready
                        width: Theme.iconSizeLarge; height: width
                        sourceSize: Qt.size(width, height)
                        source: model.thumb === "" ? model.icon : ""
                        smooth: true
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: model.thumb === "" && !icon.visible
                        text: model.url === "" ? "扶揺" : (model.title || model.url.replace(/^\w+:\/\/(www\.)?/, "")).charAt(0).toUpperCase()
                        font.pixelSize: Theme.fontSizeHuge
                        color: pageStack.palette.highlightColor
                    }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: title.height + 3 * Theme.paddingLarge
                        gradient: Gradient {
                            GradientStop { position: 0; color: "transparent" }
                            GradientStop { position: 1; color: model.color !== "" ? Qt.darker(model.color, 1.6) : Qt.rgba(0, 0, 0, 0.85) }
                        }
                    }
                    Label {
                        id: title
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Theme.paddingMedium }
                        text: model.url === "" ? qsTr("Speed Dial") : (model.title || model.url.replace(/^\w+:\/\/(www\.)?/, ""))
                        truncationMode: TruncationMode.Fade
                        font.pixelSize: Theme.fontSizeExtraSmall
                        font.bold: index === app.current
                        color: index === app.current ? Theme.highlightFromColor(pageStack.palette.highlightColor, Theme.LightOnDark) : "white"
                    }
                    Rectangle { // pressed (a moment after the touch: a scroll lights nothing), and all
                        anchors.fill: parent // through a swipe that closes it, as the home screen's covers
                        readonly property bool closing: area.swiping || away.running
                        visible: area.lit && area.pressed && !area.moved || closing
                        color: Theme.rgba(pageStack.palette.highlightBackgroundColor, closing ? Theme.opacityLow : Theme.highlightBackgroundOpacity)
                    }
                }
                // Swiped: the home screen's own closing graphic, as its covers show it (and the
                // No Home Carousel patch), coming in with the swipe; not while a tab moves.
                HighlightImage {
                    anchors.centerIn: shot
                    source: "image://theme/graphic-close-app"
                    color: Theme.lightPrimaryColor
                    scale: shot.width / Theme.coverSizeLarge.width
                    opacity: area.swiping ? -2 * card.x / card.width : away.running ? 1 : 0
                    visible: opacity > 0
                }
                Item {
                    id: round
                    anchors.fill: shot
                    visible: false
                    layer.enabled: true
                    Rectangle { anchors.fill: parent; radius: Theme.paddingMedium }
                }
            }

            // A tap shows the tab; a swipe to the left closes it (past a third of its width; the card
            // follows for half of it, no further); a long press lifts it, and a drag moves it among
            // the others.
            MouseArea {
                id: area
                anchors.fill: parent
                property point p0
                property bool moved
                property bool swiping
                property bool held
                property bool lit
                Timer { id: light; interval: 120; onTriggered: area.lit = area.pressed && !area.moved && !grid.moving }
                onPressed: function (m) {
                    if (away.running) { m.accepted = false; return } // on its way out
                    p0 = Qt.point(m.x, m.y); moved = swiping = held = lit = false; light.restart()
                }
                onPressAndHold: if (!moved) { held = moved = true; preventStealing = true; grid.interactive = false }
                onPositionChanged: function (m) {
                    if (held) {
                        // After a move the cell jumps to its new place: the card stays under the finger.
                        card.x = m.x - p0.x
                        card.y = m.y - p0.y
                        let c = cell.mapToItem(grid.contentItem, m.x, m.y)
                        let to = grid.indexAt(c.x, c.y)
                        if (to >= 0 && to !== index) page.move(index, to)
                        return
                    }
                    var dx = m.x - p0.x
                    if (!swiping && dx < -Theme.startDragDistance && Math.abs(dx) > Math.abs(m.y - p0.y)) {
                        swiping = moved = true
                        preventStealing = true
                    }
                    if (swiping) card.x = Math.max(-card.width / 2, Math.min(0, dx + Theme.startDragDistance)) // no jump at its start
                }
                onReleased: end(true)
                onCanceled: end(false)
                function end(released) {
                    preventStealing = false
                    grid.interactive = true
                    lit = false
                    if (released && swiping && card.x < -card.width / 3) away.start()
                    else settle.start()
                    swiping = held = false
                }
                onClicked: if (!moved) { app.current = index; pageStack.pop() }
            }
            ParallelAnimation {
                id: settle
                NumberAnimation { target: card; property: "x"; to: 0; duration: 200; easing.type: Easing.OutQuad }
                NumberAnimation { target: card; property: "y"; to: 0; duration: 200; easing.type: Easing.OutQuad }
            }
            // As a cover on the home screen (SwitcherItem's closeAnimation): it fades where it is, sinking a little.
            ParallelAnimation {
                id: away
                NumberAnimation { target: card; property: "opacity"; to: 0; duration: 200 }
                NumberAnimation { target: card; property: "y"; to: card.height / 4; duration: 200 }
                onFinished: app.closeTab(index)
            }
        }
        VerticalScrollDecorator {}
    }

    Item {
        id: bar
        width: parent.width
        height: Theme.itemSizeMedium
        anchors.bottom: parent.bottom
        Glass {} // the tabs end above it: nothing to blur
        IconButton {
            anchors.centerIn: parent
            width: Theme.itemSizeMedium; height: parent.height
            icon.source: "image://theme/icon-m-tab-new"
            onClicked: app.newTab() // over this page: back returns here
        }
    }

    RemorsePopup { id: remorse }
}
