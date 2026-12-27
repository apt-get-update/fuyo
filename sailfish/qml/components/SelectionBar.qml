import QtQuick 6.4
import QtWebEngine
import Sailfish.Silica 1.0
import Sailfish.WebView.Controls 1.0

// Text chosen in a page: Jolla's own selection toolbar over the browser's bar, on its glass. For
// a field, at the top: the keyboard's size is not told to the app (see Address), and it would
// hide the foot. open(web, commands): the page, and what the engine allows
// (TouchSelectionMenuRequest's flags); a tap on the page drops the choice and closes it.
Item {
    id: bar

    property bool opened
    property Item under   // the page, blurred on the glass
    property real ceiling // the highest it goes (under the notch's band)
    property var web: null
    property int commands
    property string text  // the words chosen: "" for a password, or in another site's frame
    property bool _field
    property int _asked   // a touch while the page answers: that answer opens nothing
    signal share(string text)

    function open(view, flags) {
        var asked = ++_asked
        web = view
        view.runJavaScript("(function () { var a = document.activeElement, f = a && a.type !== 'password' && typeof a.selectionStart === 'number';"
                           + " return [getSelection().toString() || (f ? a.value.substring(a.selectionStart, a.selectionEnd) : ''),"
                           + "         !!a && (f || a.type === 'password' || a.isContentEditable)]; })()",
                           WebEngineScript.ApplicationWorld, function (r) {
            if (!r || bar._asked !== asked) return
            bar.commands = flags
            bar.text = r[0].trim().slice(0, 5000)
            bar._field = r[1]
            bar.opened = true
        })
    }
    function close() {
        opened = false
        ++_asked
    }
    function act(action) { web.triggerWebAction(action) }

    width: parent.width
    height: Theme.itemSizeMedium
    y: _field ? ceiling : parent.height - height
    z: 80
    opacity: opened ? 1 : 0
    visible: opacity > 0
    Behavior on opacity { FadeAnimation { duration: 120 } }

    // Nothing chosen any more (the page's doing): it goes.
    Connections {
        target: bar.opened ? bar.web.action(WebEngineView.Unselect) : null
        function onEnabledChanged() { if (!target.enabled) bar.close() }
    }

    Glass { source: bar.under }
    MouseArea { anchors.fill: parent } // a tap beside a button stays here
    TextSelectionToolbar {
        width: parent.width
        anchors.verticalCenter: parent.verticalCenter
        horizontalSpacing: Theme.paddingSmall
        portrait: bar.width < Screen.height
        buttons: {
            var b = []
            if (bar.commands & TouchSelectionMenuRequest.Copy)
                b.push({ icon: "image://theme/icon-m-clipboard", label: qsTr("Copy"), action: function () {
                    bar.act(WebEngineView.Copy)
                    bar.act(WebEngineView.Unselect)
                    app.notice(qsTr("Copied"))
                    bar.close()
                } })
            if (bar.commands & TouchSelectionMenuRequest.Paste)
                b.push({ icon: "image://theme/icon-m-note", label: qsTr("Paste"), action: function () {
                    bar.act(WebEngineView.Paste)
                    bar.close()
                } })
            b.push({ icon: "image://theme/icon-m-select-all", label: qsTr("Select all"), action: function () { bar.act(WebEngineView.SelectAll) } })
            if (bar.text !== "")
                b.push({ icon: "image://theme/icon-m-share", label: qsTr("Share"), action: function () { bar.share(bar.text) } })
            return b
        }
    }
}
