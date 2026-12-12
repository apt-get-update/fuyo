import QtQuick 6.4
import QtQuick.Effects
import Sailfish.Silica 1.0

// Silica glass, as Ryūgin's mini player: the page under it (at a quarter size: a strong
// blur, with a margin above, as the blur reads past the top), toned to the scheme, tinted
// with the highlight dimmer, dithered, the panel's tint over it. The site's colour comes
// through the pages' palette (fuyo.qml), as Ryūgin's song colours. Fills its parent (the
// bar, the sheet), which may move.
SilicaItem {
    id: glass

    property Item source // what is under the glass (never the glass's own parent)
    property real tone: light ? 0.35 : 0.4
    property real contrast: 0 // below 0: the page's text under it flattens into colour (the address)
    readonly property bool light: Theme.colorScheme === Theme.DarkOnLight

    anchors.fill: parent
    clip: true
    palette.highlightBackgroundColor: pageStack.palette.highlightBackgroundColor
    palette.highlightDimmerColor: pageStack.palette.highlightDimmerColor

    ShaderEffectSource {
        id: under
        y: -2 * Theme.paddingLarge
        width: parent.width
        height: parent.height - y
        visible: false
        live: glass.visible
        sourceItem: glass.source
        textureSize: Qt.size(Math.ceil(width / 4), Math.ceil(height / 4))
        sourceRect: {
            // Again when the bar or the sheet moves, or the page turns.
            glass.parent.y // qmllint disable confusing-expression-statement
            glass.width // qmllint disable confusing-expression-statement
            glass.height // qmllint disable confusing-expression-statement
            if (!glass.source) return Qt.rect(0, 0, 0, 0)
            var a = under.mapToItem(glass.source, 0, 0)
            return Qt.rect(a.x, a.y, under.width, under.height)
        }
    }
    MultiEffect {
        anchors.fill: under
        source: under
        autoPaddingEnabled: false
        blurEnabled: true
        blur: 1.0
        blurMax: 64
        contrast: glass.contrast
    }
    Rectangle {
        anchors.fill: parent
        color: glass.light ? "white" : "black"
        opacity: glass.tone
    }
    Rectangle {
        anchors.fill: parent
        visible: !glass.light
        color: glass.palette.highlightDimmerColor
        opacity: 0.12
    }
    Image { // the glass's grain, at the window's own pixels
        anchors.fill: parent
        source: "qrc:/qt/qml/Sailfish/Silica/ambience/glass-dither.png"
        fillMode: Image.Tile
        smooth: false
        opacity: glass.light ? 0.6 : 1.0
    }
    PanelBackground {
        anchors.fill: parent
    }
}
