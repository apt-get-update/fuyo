import QtQuick 6.4
import Sailfish.Silica 1.0

// qmllint disable unqualified
// Falkon's site settings. With a url: that site's options (zoom, cookies, its web settings,
// its permissions), each Default (Fuyō's settings), Allow, Deny or, for a permission, Ask.
// Without: the sites that have their own settings.
Page {
    id: page

    property string url
    readonly property string server: url.replace(/^(\w+:\/\/[^\/?#]*).*$/, "$1")
    readonly property var options: (store.settings, url !== "" ? store.siteOptions(url) : [])
    readonly property var sites: (store.settings, url === "" ? store.sitesWithSettings() : [])
    readonly property var zooms: store.zoomLevels()
    // Each option's icon, Jolla's own (as the Sailfish Browser's site permissions).
    readonly property var icons: ({
        allow_cookies: "icon-m-browser-cookies",
        wa_autoload_images: "icon-m-image", wa_force_dark_mode: "icon-m-night",
        wa_fullscreen_support: "icon-m-display", wa_js_access_clipboard: "icon-m-clipboard",
        wa_js_can_paste: "icon-m-clipboard", wa_js_enabled: "icon-m-browser-javascript",
        wa_js_open_windows: "icon-m-browser-popup", wa_js_window_activation: "icon-m-tabs",
        wa_local_storage: "icon-m-storage", wa_playback_needs_gesture: "icon-m-play",
        wa_reading_from_canvas: "icon-m-imaging", wa_run_insecure_content: "icon-m-warning",
        f_geolocation: "icon-m-browser-location", f_notifications: "icon-m-browser-notifications",
        f_media_audio_capture: "icon-m-browser-microphone", f_media_video_capture: "icon-m-browser-camera",
        f_media_audio_video_capture: "icon-m-browser-camera", f_desktop_video_capture: "icon-m-computer",
        f_desktop_audio_video_capture: "icon-m-computer", f_mouse_lock: "icon-m-mouse"
    })

    allowedOrientations: Orientation.All

    // The zoom (a slider), apart from the other options (lists of choices).
    readonly property var zoom: options.filter(function (o) { return o.kind === "zoom" })[0]
    readonly property int defaultZoom: zooms.indexOf(store.settings.zoom)

    SilicaFlickable {
        id: flick
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        Column {
            id: column
            width: parent.width

            PageHeader {
                title: qsTr("Site settings")
                description: page.server.replace(/^\w+:\/\//, "")
            }

            // The sites with their own settings.
            ViewPlaceholder {
                enabled: page.url === "" && page.sites.length === 0
                text: qsTr("No site has its own settings")
                hintText: qsTr("The menu's « Site settings » sets them for the page you are on")
            }
            Repeater {
                model: page.sites
                BackgroundItem {
                    onClicked: pageStack.push(Qt.resolvedUrl("SitePage.qml"), { url: modelData })
                    Label {
                        x: Theme.horizontalPageMargin
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.replace(/^\w+:\/\//, "")
                        color: parent.highlighted ? pageStack.palette.highlightColor : Theme.primaryColor
                    }
                }
            }

            // The zoom: Fuyō's own (Default) unless moved off it.
            Item {
                visible: !!page.zoom
                width: parent.width
                height: zoomSlider.height
                Icon {
                    x: Theme.horizontalPageMargin
                    anchors.verticalCenter: parent.verticalCenter
                    source: "image://theme/icon-m-scale"
                }
                Slider {
                    id: zoomSlider
                    readonly property int step: Math.round(value)
                    width: parent.width
                    leftMargin: Theme.horizontalPageMargin + Theme.iconSizeMedium + Theme.paddingMedium
                    label: page.zoom ? page.zoom.name : ""
                    minimumValue: 0
                    maximumValue: Math.max(1, page.zooms.length - 1)
                    stepSize: 1
                    value: page.zoom && page.zoom.value >= 0 ? page.zoom.value : page.defaultZoom
                    valueText: page.zooms[step] + " %" + (step === page.defaultZoom ? " · " + qsTr("Default") : "")
                    onDownChanged: if (!down && page.zoom)
                        store.setSiteOption(page.url, page.zoom.column, step === page.defaultZoom ? -1 : step)
                }
            }

            // The site's other options. A tap on an open one closes it; an open one near the
            // foot scrolls into sight (Keel's menu does neither).
            Repeater {
                model: page.options.filter(function (o) { return o.kind !== "zoom" })
                IconComboBox {
                    id: combo
                    readonly property string columnName: modelData.column
                    icon.source: "image://theme/" + (page.icons[columnName] || "icon-m-browser-permissions")
                    readonly property var choices: [[0, qsTr("Default")], [1, qsTr("Allow")], [2, qsTr("Deny")]]
                        .concat(modelData.kind === "feature" ? [[3, qsTr("Ask")]] : [])
                    label: modelData.name
                    currentIndex: choices.findIndex(function (c) { return c[0] === modelData.value })
                    onHeightChanged: if (_menuOpen) {
                        var bottom = mapToItem(flick.contentItem, 0, height).y
                        if (bottom > flick.contentY + flick.height) flick.contentY = bottom - flick.height
                    }
                    MouseArea {
                        anchors.fill: parent
                        enabled: combo._menuOpen
                        onClicked: combo.menu.close()
                    }
                    menu: ContextMenu {
                        Repeater {
                            model: combo.choices
                            MenuItem {
                                text: modelData[1]
                                onClicked: store.setSiteOption(page.url, combo.columnName, modelData[0])
                            }
                        }
                    }
                }
            }
        }
        VerticalScrollDecorator {}
    }
}
