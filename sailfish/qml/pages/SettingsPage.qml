import QtQuick 6.4
import Sailfish.Silica 1.0

// qmllint disable unqualified
// Falkon's preferences that fit a phone, on one page as Jolla's browser has them; the lists
// (search engines, AdBlock) on their own pages. Each change is kept at once (store.set).
Page {
    id: page

    readonly property var s: store.settings

    // A setting as a choice, a switch or a text field: key, and what it shows.
    component Choice: ComboBox {
        property string key
        property var values: [] // [[value, text]]
        // A tap on it with its list open closes the list (Silica's opens it again).
        property bool _open
        onPressed: _open = menu.active
        onClicked: if (_open) Qt.callLater(menu.close)
        currentIndex: values.findIndex(function (v) { return v[0] === page.s[key] })
        menu: ContextMenu {
            Repeater {
                model: values
                MenuItem { text: modelData[1]; onClicked: store.set(key, modelData[0]) }
            }
        }
    }
    component Toggle: TextSwitch {
        property string key
        checked: !!page.s[key]
        automaticCheck: false
        onClicked: store.set(key, !checked)
    }
    component Field: TextField {
        property string key
        width: parent.width
        text: page.s[key]
        inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
        EnterKey.iconSource: "image://theme/icon-m-enter-close"
        EnterKey.onClicked: focus = false
        onActiveFocusChanged: if (!activeFocus) store.set(key, text)
    }

    // A page of its own, with its icon (as Jolla's settings list them).
    component Entry: BackgroundItem {
        property string icon
        property string text
        property string value
        property string target // its page (not "page": the settings page's own id)
        height: Theme.itemSizeMedium
        onClicked: pageStack.push(Qt.resolvedUrl(target))
        Icon {
            id: mark
            x: Theme.horizontalPageMargin
            anchors.verticalCenter: parent.verticalCenter
            source: parent.icon
            sourceSize: Qt.size(Theme.iconSizeMedium, Theme.iconSizeMedium) // an .svg of ours too
            highlighted: parent.highlighted
        }
        Label {
            anchors { left: mark.right; leftMargin: Theme.paddingLarge; right: shown.left; rightMargin: Theme.paddingMedium; verticalCenter: parent.verticalCenter }
            text: parent.text
            truncationMode: TruncationMode.Fade
            color: parent.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
        }
        Label {
            id: shown
            anchors { right: parent.right; rightMargin: Theme.horizontalPageMargin; verticalCenter: parent.verticalCenter }
            text: parent.value
            color: pageStack.palette.highlightColor
        }
    }

    allowedOrientations: Orientation.All

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        Column {
            id: column
            width: parent.width

            PageHeader { title: qsTr("Settings") }

            SectionHeader { text: qsTr("Start") }
            TextSwitch {
                text: qsTr("Restore tabs")
                description: qsTr("Else Fuyō starts on the Speed Dial")
                checked: page.s.startup === "session"
                automaticCheck: false
                onClicked: store.set("startup", checked ? "speeddial" : "session")
            }

            SectionHeader { text: qsTr("Search") }
            ValueButton {
                label: qsTr("Search engine")
                value: page.s.engine
                description: qsTr("Others by their shortcut in the address field: w kyoto")
                onClicked: pageStack.push(Qt.resolvedUrl("SearchPage.qml"))
            }
            Toggle {
                key: "suggestions"
                text: qsTr("Search suggestions")
                description: qsTr("The engine suggests as you type: your words go to it.")
            }

            // What every site gets; a site's own settings change it for that site.
            SectionHeader { text: qsTr("Sites") }
            Toggle {
                key: "tint"
                text: qsTr("Site colour")
                description: qsTr("The bar and the pages take the site's colour.")
            }
            Toggle {
                key: "notch"
                visible: Screen.topCutout.height > 0
                text: qsTr("Hide the notch")
                description: qsTr("In portrait, the page starts under a black band over the camera.")
            }
            Toggle { key: "javascript"; text: qsTr("JavaScript") }
            Toggle { key: "images"; text: qsTr("Load images") }
            Toggle {
                key: "desktop"
                text: qsTr("Desktop sites")
                description: qsTr("Asks sites for their desktop pages")
            }
            Slider {
                width: parent.width
                label: qsTr("Page zoom")
                minimumValue: 50
                maximumValue: 200
                stepSize: 10
                value: page.s.zoom
                valueText: value + " %"
                onDownChanged: if (!down) store.set("zoom", value)
            }
            Choice {
                key: "cookies"
                label: qsTr("Cookies")
                values: [[0, qsTr("All")], [1, qsTr("No third-party")], [2, qsTr("None")]]
            }
            ValueButton {
                label: qsTr("Sites with their own settings")
                value: store.sitesWithSettings().length
                onClicked: pageStack.push(Qt.resolvedUrl("SitePage.qml"))
            }

            SectionHeader { text: qsTr("Privacy") }
            Toggle { key: "history"; text: qsTr("Keep history") }
            Toggle {
                key: "cookieBanners"
                text: qsTr("Refuse cookie banners")
                description: qsTr("Answers a site's cookie question with no, as DuckDuckGo does")
            }
            Toggle { key: "clearOnExit"; text: qsTr("Clear history, cookies and cache on exit") }
            ButtonLayout {
                Button {
                    text: qsTr("Clear now")
                    onClicked: remorse.execute(qsTr("Clearing history, cookies and cache"), function () {
                        store.clearHistory()
                        store.clearSiteData()
                    })
                }
            }
            ValueButton {
                label: qsTr("Passwords")
                value: store.passwords().length
                onClicked: pageStack.push(Qt.resolvedUrl("PasswordsPage.qml"))
            }

            SectionHeader { text: qsTr("Content") }
            Entry {
                icon: "image://theme/icon-m-vpn" // a shield
                text: qsTr("AdBlock")
                value: page.s.adblock ? qsTr("On") : qsTr("Off")
                target: "AdBlockPage.qml"
            }
            Entry {
                icon: Qt.resolvedUrl("../../data/monkey.svg") // GreaseMonkey's, in Jolla's lines
                text: qsTr("User scripts")
                value: store.greasemonkey.enabled ? qsTr("On") : qsTr("Off") // qmllint disable unqualified
                target: "UserScriptsPage.qml"
            }
            Field {
                key: "invidious"
                label: qsTr("Invidious (YouTube opens there; empty: YouTube)")
                placeholderText: qsTr("Invidious")
            }

            SectionHeader { text: qsTr("Downloads") }
            Toggle { key: "downloadAsk"; text: qsTr("Choose the folder for each download") }

            SectionHeader { text: qsTr("About") }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                color: pageStack.palette.secondaryHighlightColor
                font.pixelSize: Theme.fontSizeSmall
                text: qsTr("扶揺 Fuyō, the whirlwind that carries the great bird ninety thousand li up.\n"
                           + "After KDE's Falkon: its bookmarks, history, search engines and Speed Dial files, shared with the desktop.\n"
                           + "GPL-3.0-or-later.")
            }
        }
        VerticalScrollDecorator {}
    }
    RemorsePopup { id: remorse }
}
