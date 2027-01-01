import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// qmllint disable unqualified
// The saved passwords (Falkon's AutoFill): a long press copies the name or password, or removes
// the login; pull down: remove them all. Under them: the sites never saved on.
Page {
    id: page

    property var logins: store.passwords()
    property var never: store.passwordExceptions()

    allowedOrientations: Orientation.All

    Connections {
        target: store
        function onPasswordsChanged() { page.logins = store.passwords(); page.never = store.passwordExceptions() }
    }

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        PullDownMenu {
            visible: page.logins.length > 0
            MenuItem {
                text: qsTr("Remove all passwords")
                onClicked: remorse.execute(qsTr("Removing all passwords"), function () { store.removeAllPasswords() })
            }
        }

        Column {
            id: column
            width: parent.width

            PageHeader { title: qsTr("Passwords") }
            TextSwitch {
                text: qsTr("Offer to save passwords")
                description: qsTr("Kept in Falkon's database on the phone, not encrypted (Falkon's default)")
                checked: store.settings.passwords
                automaticCheck: false
                onClicked: store.set("passwords", !checked)
            }
            TextSwitch {
                text: qsTr("Fill in saved passwords")
                checked: store.settings.fillPasswords
                automaticCheck: false
                onClicked: store.set("fillPasswords", !checked)
            }
            // The better place for them: Boris Solodki's keyboard (a tap opens its site).
            BackgroundItem {
                id: keepass
                height: words.height + 2 * Theme.paddingMedium
                onClicked: { app.openTab("https://github.com/solboki/keepass-kbd"); app.toSite() }
                Icon {
                    id: key
                    x: Theme.horizontalPageMargin
                    anchors.verticalCenter: parent.verticalCenter
                    source: "image://theme/icon-m-keys"
                    highlighted: keepass.highlighted
                }
                Column {
                    id: words
                    anchors { left: key.right; leftMargin: Theme.paddingLarge; right: parent.right; rightMargin: Theme.horizontalPageMargin; verticalCenter: parent.verticalCenter }
                    Label {
                        width: parent.width
                        text: "KeePass Keyboard"
                        truncationMode: TruncationMode.Fade
                        color: keepass.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                    Label {
                        width: parent.width
                        text: qsTr("Safer: a keyboard that types the logins of your own KeePass file, in every app")
                        wrapMode: Text.Wrap
                        font.pixelSize: Theme.fontSizeExtraSmall
                        color: keepass.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                    }
                }
            }

            ViewPlaceholder {
                enabled: page.logins.length === 0 && store.settings.passwords
                text: qsTr("No passwords yet")
                hintText: qsTr("Fuyō offers to keep one when you log in on a site")
            }
            Repeater {
                model: page.logins
                ListItem {
                    id: item
                    contentHeight: Theme.itemSizeMedium
                    menu: ContextMenu {
                        MenuItem {
                            text: qsTr("Copy name")
                            onClicked: { Clipboard.text = modelData.username; app.notice(qsTr("Name copied")) }
                        }
                        MenuItem {
                            text: qsTr("Copy password")
                            onClicked: { Clipboard.text = modelData.password; app.notice(qsTr("Password copied")) }
                        }
                        MenuItem {
                            text: qsTr("Remove")
                            onClicked: { var id = modelData.id; item.remorseDelete(function () { store.removePassword(id) }) }
                        }
                    }
                    Column {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        anchors.verticalCenter: parent.verticalCenter
                        Label {
                            width: parent.width
                            text: modelData.host // http:// shown: not encrypted
                            truncationMode: TruncationMode.Fade
                            color: item.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                        }
                        Label {
                            width: parent.width
                            text: modelData.username || qsTr("(no name)")
                            truncationMode: TruncationMode.Fade
                            font.pixelSize: Theme.fontSizeExtraSmall
                            color: item.highlighted ? pageStack.palette.secondaryHighlightColor : Theme.secondaryColor
                        }
                    }
                }
            }

            SectionHeader {
                visible: page.never.length > 0
                text: qsTr("Never saved on")
            }
            Repeater {
                model: page.never
                ListItem {
                    id: site
                    menu: ContextMenu {
                        MenuItem {
                            text: qsTr("Remove")
                            onClicked: { var s = modelData; site.remorseDelete(function () { store.removePasswordException(s) }) }
                        }
                    }
                    Label {
                        x: Theme.horizontalPageMargin
                        width: parent.width - 2 * x
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData
                        truncationMode: TruncationMode.Fade
                        color: site.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                }
            }
        }
        VerticalScrollDecorator {}
    }

    RemorsePopup { id: remorse }
}
