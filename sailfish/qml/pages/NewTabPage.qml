import QtQuick 6.4
import Sailfish.Silica 1.0
import "../components"

// A new tab: the address on its own page, as over a loaded page (the field, the Speed Dial until
// a key is typed, then the suggestions); nothing else. No tab is made until Enter or a dial (an
// empty tab takes the address itself); back (the dot) cancels.
Page {
    id: page

    allowedOrientations: Orientation.All
    // The keyboard once the page is in, not during its push.
    onStatusChanged: if (status === PageStatus.Active && !entry.opened) entry.open("")

    Address {
        id: entry
        onPage: true
        air: page.isPortrait ? Theme.itemSizeLarge : Theme.itemSizeSmall // the field under the back dot's band
        onGo: function (text) {
            app.browser.load(text, !app.browser.empty) // qmllint disable unqualified
            app.toSite() // qmllint disable unqualified
        }
        onHold: function (url, name, folder) { app.browser.dialMenu(url, name, folder, sheet, remorse) } // qmllint disable unqualified
    }
    Sheet { id: sheet }
    RemorsePopup { id: remorse }
}
