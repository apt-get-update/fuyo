import QtQuick 6.4
import Sailfish.Silica 1.0

// The card, as Ryūgin's: the page's picture dissolved into the ambience; at the top the
// site in its colour, then the title. An empty tab: the last 3 pages' pictures; with none, the
// app's icon. One action: a new tab.
CoverBackground {
    id: cover

    readonly property var tab: app.tab
    readonly property bool idle: !tab || tab.url === ""
    readonly property var idleArt: {
        var out = []
        for (let i = app.tabs.count - 1; idle && i >= 0 && out.length < 3; --i)
            if (app.tabs.get(i).thumb !== "") out.push(app.tabs.get(i).thumb)
        return out
    }
    // On the picture's shade the text is light, whatever the ambience.
    readonly property bool shaded: art.visible && Theme.colorScheme === Theme.DarkOnLight
    readonly property color ink: shaded ? Theme.highlightFromColor(app.tint, Theme.LightOnDark) : app.tint

    component Picture: Image { // a page, from its top
        sourceSize.width: width
        fillMode: Image.PreserveAspectCrop
        verticalAlignment: Image.AlignTop
        asynchronous: true
        clip: true
    }

    CoverPlaceholder {
        visible: cover.idle && cover.idleArt.length === 0
        text: "扶揺 Fuyō"
        icon.source: "/usr/share/icons/hicolor/172x172/apps/fuyo.png"
    }

    // An empty tab: one large picture, two small ones under it (dimmed).
    Item {
        anchors.fill: parent
        visible: cover.idle

        Picture {
            id: large
            width: parent.width
            height: cover.idleArt.length > 1 ? width : parent.height
            source: cover.idleArt.length > 0 ? cover.idleArt[0] : ""
        }
        Picture {
            id: second
            anchors.top: large.bottom
            width: cover.idleArt.length > 2 ? parent.width / 2 : parent.width
            height: parent.height - large.height
            opacity: Theme.opacityLow
            source: cover.idleArt.length > 1 ? cover.idleArt[1] : ""
        }
        Picture {
            anchors { top: second.top; left: second.right }
            width: parent.width / 2
            height: second.height
            opacity: Theme.opacityLow
            source: cover.idleArt.length > 2 ? cover.idleArt[2] : ""
        }
    }

    Picture {
        id: art
        anchors.fill: parent
        visible: !cover.idle && status === Image.Ready
        opacity: 0.4
        source: cover.idle ? "" : cover.tab.thumb
    }
    Rectangle {
        visible: art.visible
        width: parent.width
        height: column.y + column.height + 2 * Theme.paddingLarge
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, Theme.opacityHigh) }
            GradientStop { position: 0.6; color: Qt.rgba(0, 0, 0, Theme.opacityLow) }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }

    Column {
        id: column
        x: Theme.paddingMedium
        y: Theme.paddingMedium
        width: parent.width - 2 * Theme.paddingMedium
        spacing: Theme.paddingSmall
        visible: !cover.idle

        Label { // the site
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(implicitWidth, parent.width)
            truncationMode: TruncationMode.Fade
            maximumLineCount: 1
            font.pixelSize: Theme.fontSizeSmall
            lineHeightMode: Text.FixedHeight
            lineHeight: Theme.itemSizeMedium / 2 // aligned with the clock cover's text
            color: cover.ink
            text: cover.idle ? "" : store.host(cover.tab.url, true).replace(/^www\./, "") // qmllint disable unqualified
        }
        Label { // the page's title, without its last part, the site's name (after " - ", " | "...)
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(implicitWidth, parent.width)
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            textFormat: Text.PlainText
            font.pixelSize: Theme.fontSizeMedium
            lineHeightMode: Text.FixedHeight
            lineHeight: Theme.itemSizeMedium / 2
            color: cover.shaded ? Theme.lightPrimaryColor : Theme.primaryColor
            text: cover.idle ? "" : cover.tab.title.replace(/\s+[-|–—·:]\s+[^-|–—·:]*$/, "")
        }
    }

    // One action: a new tab (an empty tab already open: its address page).
    CoverActionList {
        iconBackground: art.visible || cover.idleArt.length > 0
        CoverAction {
            iconSource: "image://theme/icon-cover-new"
            onTriggered: {
                app.toSite()
                app.activate()
                app.newTab()
            }
        }
    }
}
