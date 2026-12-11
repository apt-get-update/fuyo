import QtQuick 6.4
import Sailfish.Silica 1.0

// qmllint disable unqualified
// The user scripts (Falkon's GreaseMonkey): all on or off, then each one (a tap turns it on or
// off, a long press removes it). A tap on a link to a .user.js file (Greasy Fork's Install)
// asks to install it.
Page {
    id: page

    readonly property var gm: store.greasemonkey
    property var scripts: gm.scripts()
    Connections { target: page.gm; function onScriptsChanged() { page.scripts = page.gm.scripts() } }

    allowedOrientations: Orientation.All

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        Column {
            id: column
            width: parent.width

            PageHeader { title: qsTr("User scripts") }
            TextSwitch {
                text: qsTr("Run user scripts")
                checked: page.gm.enabled
                automaticCheck: false
                onClicked: page.gm.enabled = !page.gm.enabled
            }

            SectionHeader { text: qsTr("Scripts") }
            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                visible: page.scripts.length === 0
                wrapMode: Text.Wrap
                color: pageStack.palette.secondaryHighlightColor
                font.pixelSize: Theme.fontSizeSmall
                text: qsTr("None yet. A tap on a link to a .user.js file, as Greasy Fork's « Install », adds one.")
            }
            Repeater {
                model: page.scripts
                TextSwitch {
                    text: modelData.name + (modelData.version ? "  " + modelData.version : "")
                    description: modelData.description
                    enabled: page.gm.enabled
                    checked: modelData.enabled
                    automaticCheck: false
                    onClicked: page.gm.setScriptEnabled(modelData.fullName, !modelData.enabled)
                    onPressAndHold: {
                        var name = modelData.fullName
                        remorse.execute(qsTr("Removing %1").arg(modelData.name), function () { page.gm.removeScript(name) })
                    }
                }
            }
        }
        VerticalScrollDecorator {}
    }

    RemorsePopup { id: remorse }
}
