import QtQuick 6.4
import Sailfish.Silica 1.0
import Sailfish.Silica.Background 1.0

// Silica glass, from Silica's own parts, as Lipstick blurs behind its dialogs: the page under
// it captured live (the panel's rect, with a margin above, as the blur reads past the top),
// blurred by the scheme's wallpaper filter (Filters.glassBlurDark, glassBlurLight on a light
// scheme), toned to the scheme, tinted with the highlight dimmer, Silica's glass pattern at
// 10 %, the panel's tint over it. The site's colour comes through the pages' palette
// (fuyo.qml), as Ryūgin's song colours. Fills its parent (the bar, the sheet), which may move.
// Needs Keel silica 36.15: FilteredImage over a live source, the theme's pattern tile.
SilicaItem {
    id: glass

    // What is under the glass: never the glass's parent, nor anything that holds the glass
    // (the capture would hold the glass, and the filters would run again on every frame).
    property Item source
    property real tone: light ? 0.35 : 0.4
    property real contrast: 0 // below 0: blurred further, the page's text under it flattens into colour (the address)
    readonly property bool light: palette.colorScheme === Theme.DarkOnLight

    anchors.fill: parent
    clip: true
    palette.highlightBackgroundColor: pageStack.palette.highlightBackgroundColor
    palette.highlightDimmerColor: pageStack.palette.highlightDimmerColor

    // Drawn but zero-sized: a texture for the filters, nothing on screen.
    ShaderEffectSource {
        id: under
        readonly property real margin: 2 * Theme.paddingLarge
        width: 0
        height: 0
        live: glass.visible
        sourceItem: glass.source
        textureSize: Qt.size(Math.ceil(glass.width / 4), Math.ceil((glass.height + under.margin) / 4))
        sourceRect: {
            // Again when the bar or the sheet moves, or the page turns.
            glass.parent.x // qmllint disable confusing-expression-statement
            glass.parent.y // qmllint disable confusing-expression-statement
            glass.width // qmllint disable confusing-expression-statement
            glass.height // qmllint disable confusing-expression-statement
            if (!glass.source) return Qt.rect(0, 0, 0, 0)
            var a = glass.mapToItem(glass.source, 0, -under.margin)
            return Qt.rect(a.x, a.y, glass.width, glass.height + under.margin)
        }
    }
    GlassBlur { // contrast below 0: once more, smaller
        id: flatten
        readonly property int side: Math.max(16, Math.round(192 * (1 + glass.contrast)))
        size: Qt.size(side, side)
        deviation: 4
        repetitions: 2
    }
    FilteredImage {
        id: blurred
        y: -under.margin
        width: parent.width
        height: parent.height + under.margin
        sourceItem: under
        filters: {
            var scheme = glass.light ? Filters.glassBlurLight : Filters.glassBlurDark
            return glass.contrast < 0 ? [scheme, flatten] : [scheme]
        }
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
    Image { // the glass's grain: Silica's pattern tile at 10 %, at the window's own pixels
        anchors.fill: parent
        source: "image://theme/graphic-shader-texture"
        fillMode: Image.Tile
        smooth: false
        opacity: 0.1
    }
    PanelBackground {
        anchors.fill: parent
    }
}
