import QtQuick
import Sailfish.Silica 1.0

// In place of Jolla's: the colour the test gives.
Page {
    readonly property bool fakeColour: true
    property QtObject contentItem
    property string initialColor
    function give(colour) {
        contentItem.sendAsyncMessage("colorresponse", { accepted: true, color: colour })
        pageStack.pop()
    }
}
