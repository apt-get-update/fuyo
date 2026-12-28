import QtQuick

// In place of Jolla's: opens no page, answers what the test gives (test_touch.py's Upload), the
// same way (contentItem.sendAsyncMessage).
Item {
    readonly property bool fakePicker: true
    property int winId
    property QtObject contentItem
    property string mimeType
    property int mode
    property Item pageStack
    function give(paths) {
        contentItem.sendAsyncMessage("filepickerresponse", { winId: winId, accepted: paths.length > 0, items: paths })
        destroy()
    }
}
