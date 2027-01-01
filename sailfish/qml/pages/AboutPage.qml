import QtQuick 6.4
import Sailfish.Silica 1.0

// qmllint disable unqualified
// The name and version, the engine and how far its security fixes go, whose work it builds on.
// (Laid out after The Browser's, Tomasz Sterna.)
Page {
    id: page

    property alias icon: icon

    function show(url) { app.openTab(url); app.toSite() }

    // A project it builds on: its name (a tap opens its site), and what comes from it.
    component Thanks: BackgroundItem {
        id: thanks
        property string name
        property string what
        property string url
        height: words.height + 2 * Theme.paddingMedium
        onClicked: page.show(url)
        Column {
            id: words
            x: Theme.horizontalPageMargin
            width: parent.width - 2 * x
            anchors.verticalCenter: parent.verticalCenter
            Label {
                width: parent.width
                text: thanks.name
                truncationMode: TruncationMode.Fade
                color: thanks.highlighted ? page.palette.highlightColor : page.palette.primaryColor
            }
            Label {
                width: parent.width
                text: thanks.what
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeExtraSmall
                color: thanks.highlighted ? page.palette.secondaryHighlightColor : page.palette.secondaryColor
            }
        }
    }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: content.height + Theme.paddingLarge

        PullDownMenu {
            MenuItem {
                visible: engine.licences !== ""
                text: qsTr("Licences")
                onClicked: page.show(engine.licences)
            }
            MenuItem {
                text: qsTr("Source code")
                onClicked: page.show("https://github.com/apt-get-update/fuyo")
            }
        }

        Column {
            id: content
            width: parent.width

            PageHeader { title: qsTr("About Fuyō") }

            Image {
                id: icon
                anchors.horizontalCenter: parent.horizontalCenter
                width: Theme.iconSizeExtraLarge
                height: width
                sourceSize: Qt.size(width, height)
                source: "../../icons/172.png"
            }
            Item { width: 1; height: Theme.paddingLarge }
            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "扶揺 Fuyō " + Qt.application.version
                font.pixelSize: Theme.fontSizeLarge
                color: page.palette.highlightColor
            }
            // 扶揺, the whirlwind Peng rides up (Zhuangzi 1)
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: qsTr("The great bird's whirlwind") + "\nGPL-3.0-or-later"
                font.pixelSize: Theme.fontSizeExtraSmall
                color: page.palette.secondaryColor
            }

            SectionHeader { text: qsTr("Engine") }
            DetailItem { label: "Qt WebEngine"; value: engine.version }
            DetailItem { label: "Chromium"; value: engine.chromium }
            DetailItem { label: qsTr("Security fixes up to"); value: "Chromium " + engine.security }
            DetailItem { label: "Qt"; value: engine.qt }

            SectionHeader { text: qsTr("Built on") }
            Thanks { name: "KDE Falkon"; what: qsTr("Ad blocker, bookmarks, history, passwords, user scripts"); url: "https://www.falkon.org" }
            Thanks { name: "Keel"; what: qsTr("Silica on Qt 6"); url: "https://github.com/patrickjquinn/shipwright-open" }
            Thanks { name: "RooTitanium"; what: qsTr("Video decoded by the phone's hardware"); url: "https://github.com/RootGPT-YouTube/RooTitanium-SailfishOS" }
            Thanks { name: "The Browser"; what: qsTr("Pages drawn by the phone's graphics chip"); url: "https://git.chrome.pl/RedHerring/-/packages" }
            Thanks { name: "Autoconsent"; what: qsTr("Refusing cookie banners"); url: "https://github.com/duckduckgo/autoconsent" }
            Thanks { name: "Readability"; what: qsTr("Reader mode, as in Firefox"); url: "https://github.com/mozilla/readability" }
        }
        VerticalScrollDecorator {}
    }
}
