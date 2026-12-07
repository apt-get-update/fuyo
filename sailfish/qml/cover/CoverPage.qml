import QtQuick 6.4
import Sailfish.Silica 1.0

// The card: the current page's picture, its title on a shade and its site's colour at the foot; one
// action: a new tab.
CoverBackground {
    id: cover

    readonly property var tab: app.tab

    Item { // the picture at full width, from its top (no fillMode: see TabsPage)
        anchors.fill: parent
        clip: true
        Image {
            width: parent.width
            height: implicitWidth > 0 ? Math.max(parent.height, width * implicitHeight / implicitWidth) : 0
            source: cover.tab ? cover.tab.thumb : ""
        }
    }
    Rectangle { // a shade at the foot (as Ryūgin's cover)
        visible: cover.tab && cover.tab.url !== ""
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: parent.height * 0.6
        gradient: Gradient {
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 0.6; color: Qt.rgba(0, 0, 0, 0.55) }
        }
    }
    Rectangle { // the site's colour, as a band at the foot
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: parent.height / 3
        gradient: Gradient {
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 1; color: app.siteColor.a > 0 ? app.siteColor : Theme.rgba(Theme.highlightBackgroundColor, 0.5) }
        }
    }
    Label { // the page's title, short (its last part, the site's name after " - ", " | "..., left
            // out; else its host), on the shade over the action
        visible: cover.tab && cover.tab.url !== ""
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom
                  margins: Theme.paddingLarge; bottomMargin: Theme.itemSizeSmall }
        text: !cover.tab ? "" : cover.tab.title ? cover.tab.title.replace(/\s+[-|–—·:]\s+[^-|–—·:]*$/, "")
                                                : cover.tab.url.replace(/^\w+:\/\/(www\.)?/, "").replace(/\/.*$/, "")
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
        font.pixelSize: Theme.fontSizeSmall
        color: "white"
    }
    CoverPlaceholder {
        visible: !cover.tab || cover.tab.url === ""
        text: "扶揺 Fuyō"
        icon.source: "/usr/share/icons/hicolor/172x172/apps/fuyo.png"
    }
    // One action: a new tab (an empty tab already open: its address page).
    CoverActionList {
        CoverAction {
            iconSource: "image://theme/icon-cover-new"
            onTriggered: {
                app.toSite()
                app.activate()
                if (!cover.tab || cover.tab.url === "") app.browser.openAddress(false)
                else app.newTab()
            }
        }
    }
}
