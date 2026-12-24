import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// Falkon's preferences that fit a phone, on one page as Jolla's browser has them: the pages of
// their own first (AdBlock, user scripts, redirects), then few words; clearing in the pulley.
// Each change is kept at once (store.set).
Page {
    id: page

    readonly property var s: store.settings

    // A setting as a choice (with its icon) or a switch (none, as Jolla's browser settings): key, and what it shows.
    component Choice: IconComboBox {
        id: choice
        property string key
        property var values: [] // [[value, text]]
        // A tap on it with its list open closes the list (Silica's opens it again), as the
        // site settings' choices.
        MouseArea { anchors.fill: parent; enabled: (choice.menu as ContextMenu).active; onClicked: choice.menu.close() }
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

    // A page of its own (or an action), with its icon (as Jolla's settings list them).
    component Entry: BackgroundItem {
        id: entry // (inside, "parent" is Silica's content item, not the row)
        property string icon
        property string text
        property string description
        property string value
        property string target // its page (not "page": the settings page's own id)
        property var action    // else, what a tap does
        height: Math.max(Theme.itemSizeMedium, words.height + 2 * Theme.paddingMedium)
        onClicked: action ? action() : pageStack.push(Qt.resolvedUrl(target))
        Icon {
            id: mark
            x: Theme.horizontalPageMargin
            anchors.verticalCenter: parent.verticalCenter
            source: entry.icon
            sourceSize: Qt.size(Theme.iconSizeMedium, Theme.iconSizeMedium) // an .svg of ours too
            highlighted: entry.highlighted
        }
        Column {
            id: words
            anchors { left: mark.right; leftMargin: Theme.paddingLarge; right: shown.left; rightMargin: Theme.paddingMedium; verticalCenter: parent.verticalCenter }
            Label {
                width: parent.width
                text: entry.text
                truncationMode: TruncationMode.Fade
                color: entry.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
            }
            Label {
                width: parent.width
                visible: entry.description !== ""
                text: entry.description
                wrapMode: Text.Wrap
                font.pixelSize: Theme.fontSizeExtraSmall
                color: entry.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
            }
        }
        Label {
            id: shown
            anchors { right: parent.right; rightMargin: Theme.horizontalPageMargin; verticalCenter: parent.verticalCenter }
            text: entry.value
            color: pageStack.palette.highlightColor
        }
    }

    allowedOrientations: Orientation.All

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        PullDownMenu {
            MenuItem { text: qsTr("Clear…"); onClicked: pageStack.push(clearDialog) }
        }

        Column {
            id: column
            width: parent.width

            PageHeader { title: qsTr("Settings") }

            // The pages of their own first, with their icons (as Jolla's settings list them).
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
            Entry {
                icon: "image://theme/icon-m-shuffle" // the desktop plugin's
                text: qsTr("Redirects")
                readonly property int on: page.s.redirects.split("\n").filter(function (l) { return /^\s*[^#\s][^=]*=\s*\S/.test(l) }).length
                value: on > 0 ? qsTr("%1 on").arg(on) : qsTr("Off")
                target: "RedirectsPage.qml"
            }

            SectionHeader { text: qsTr("General") }
            TextSwitch {
                text: qsTr("Restore tabs")
                checked: page.s.startup === "session"
                automaticCheck: false
                onClicked: store.set("startup", checked ? "speeddial" : "session")
            }
            Toggle { key: "downloadAsk"; text: qsTr("Choose the folder for each download") }
            Entry {
                visible: !page.s.downloadAsk
                icon: "image://theme/icon-m-folder"
                text: qsTr("Download folder")
                value: page.s.downloads.replace(/^\/home\/[^\/]+/, "~")
                action: function () {
                    var folder = pageStack.push(Qt.createQmlObject("import QtQuick; import Sailfish.Pickers 1.0; Component { FolderPickerDialog {} }", page),
                                                { title: qsTr("Download folder") })
                    folder.accepted.connect(function () { store.set("downloads", folder.selectedPath) })
                }
            }

            SectionHeader { text: qsTr("Search") }
            Entry {
                icon: "image://theme/icon-m-search"
                text: qsTr("Search engine")
                value: page.s.engine
                description: qsTr("Others by their shortcut in the address field: w kyoto")
                target: "SearchPage.qml"
            }
            Toggle {
                key: "suggestions"
                text: qsTr("Search suggestions")
                description: qsTr("Your words go to the engine as you type")
            }

            // What every site gets; the page menu and a site's own settings change it for one.
            SectionHeader { text: qsTr("Sites") }
            Toggle { key: "tint"; text: qsTr("Site colour") }
            Toggle { key: "notch"; visible: Screen.topCutout.height > 0; text: qsTr("Hide the notch") }
            Toggle { key: "javascript"; text: qsTr("JavaScript") }
            Toggle { key: "images"; text: qsTr("Load images") }
            Slider {
                width: parent.width
                label: qsTr("Default zoom")
                minimumValue: 50
                maximumValue: 200
                stepSize: 10
                value: page.s.zoom
                valueText: value + " %"
                onDownChanged: if (!down) store.set("zoom", value)
            }
            Entry {
                icon: "image://theme/icon-m-browser-permissions"
                text: qsTr("Sites with their own settings")
                value: store.sitesWithSettings().length
                target: "SitePage.qml"
            }

            SectionHeader { text: qsTr("Privacy") }
            Choice {
                key: "cookies"
                icon.source: "image://theme/icon-m-browser-cookies"
                label: qsTr("Cookies")
                values: [[0, qsTr("All")], [1, qsTr("No third-party")], [2, qsTr("None")]]
            }
            Toggle { key: "history"; text: qsTr("Keep history") }
            Toggle { key: "cookieBanners"; text: qsTr("Refuse cookie banners") }
            Toggle { key: "clearOnExit"; text: qsTr("Clear on exit") }
            Entry {
                icon: "image://theme/icon-m-keys"
                text: qsTr("Passwords")
                value: store.passwords().length
                target: "PasswordsPage.qml"
            }

            SectionHeader { text: qsTr("About") }
            // As Ryūgin's: the name, version and tagline (扶揺, the whirlwind Peng rides up, Zhuangzi 1),
            // whose work it builds on, the licence.
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                wrapMode: Text.Wrap
                textFormat: Text.StyledText
                linkColor: pageStack.palette.highlightColor
                font.pixelSize: Theme.fontSizeExtraSmall
                color: pageStack.palette.secondaryColor
                text: "扶揺 Fuyō" + (Qt.application.version ? " " + Qt.application.version : "")
                      + qsTr(", the great bird's whirlwind.") + "<br>"
                      + qsTr("Built on %1's code.").arg("<a href=\"https://www.falkon.org\">KDE Falkon</a>") + "<br>"
                      + "GPL-3.0-or-later"
                onLinkActivated: function (link) { Qt.openUrlExternally(link) }
            }
        }
        VerticalScrollDecorator {}
    }
    RemorsePopup { id: remorse }

    // Clear, as Falkon's Clear recent history: since when, and what.
    Component {
        id: clearDialog
        Dialog {
            canAccept: history.checked || cookies.checked || cache.checked
            onAccepted: {
                var now = new Date(), today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
                var since = [now - 3600000, today.getTime(), now - 7 * 86400000, 0][when.currentIndex]
                var h = history.checked, c = cookies.checked, k = cache.checked
                remorse.execute(qsTr("Clearing"), function () { store.clear(since, h, c, k) })
            }
            Column {
                width: parent.width
                DialogHeader { title: qsTr("Clear"); acceptText: qsTr("Clear") }
                IconComboBox {
                    id: when
                    icon.source: "image://theme/icon-m-time"
                    label: qsTr("Since")
                    MouseArea { anchors.fill: parent; enabled: (when.menu as ContextMenu).active; onClicked: when.menu.close() }
                    menu: ContextMenu {
                        MenuItem { text: qsTr("Last hour") }
                        MenuItem { text: qsTr("Today") }
                        MenuItem { text: qsTr("Last 7 days") }
                        MenuItem { text: qsTr("Always") }
                    }
                }
                TextSwitch { id: history; checked: true; text: qsTr("History") }
                TextSwitch {
                    id: cookies
                    checked: true
                    text: qsTr("Cookies")
                    description: when.currentIndex < 3 ? qsTr("Those set since Fuyō started") : ""
                }
                TextSwitch {
                    id: cache
                    text: qsTr("Cache")
                    description: qsTr("Always all of it")
                }
            }
        }
    }
}
