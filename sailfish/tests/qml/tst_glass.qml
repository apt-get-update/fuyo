// tst_glass: Glass.qml (the address bar's, the toolbar's and the sheet's glass) on Keel's
// native parts: over a coloured page, it is blurred (no sharp edge left), toned by the colour
// scheme, grained with Silica's pattern tile, follows its panel as it moves, and uses no
// MultiEffect and no Keel file (qrc:/qt/qml/Sailfish/...); the pixel checks in the dark and
// the light scheme. Run by tests/qml.sh: offscreen (the software scene graph: FilteredImage
// reads no item texture there, so the blur's pixel checks skip) and, under Xvfb, on OpenGL
// (every check).
import QtQuick
import QtTest 1.0
import Sailfish.Silica 1.0
import Sailfish.Silica.Background 1.0
import "../../qml/components"

Item {
    id: root
    width: 320
    height: 480

    // The app's page stack, whose palette the glass reads (as in BrowserPage, by scope).
    SilicaControl { id: pageStack }

    // The page: green on top, under it red on the left and blue on the right (a sharp edge
    // at x = 160).
    Item {
        id: page
        anchors.fill: parent
        Rectangle { width: parent.width; height: 240; color: "#00ff00" }
        Rectangle { y: 240; width: 160; height: 240; color: "#ff0000" }
        Rectangle { x: 160; y: 240; width: 160; height: 240; color: "#0000ff" }
    }

    // The panel: over the page, never inside it.
    Item {
        id: bar
        y: 360
        width: parent.width
        height: 80
        Glass { id: glass; source: page }
    }

    TestCase {
        name: "Glass"
        when: windowShown

        function walk(item, out) {
            out.push(item)
            for (let i = 0; i < item.children.length; ++i)
                walk(item.children[i], out)
            return out
        }
        function find(type) {
            let all = walk(glass, [])
            for (let i = 0; i < all.length; ++i)
                if (all[i] instanceof type)
                    return all[i]
            return null
        }
        function grain() {
            let all = walk(glass, [])
            for (let i = 0; i < all.length; ++i)
                if (all[i] instanceof Image && String(all[i].source).indexOf("graphic-shader-texture") >= 0)
                    return all[i]
            return null
        }
        function gpuOnly() {
            if (GraphicsInfo.api === GraphicsInfo.Software)
                skip("the software scene graph reads no item texture (run under Xvfb on OpenGL)")
        }
        function scheme(light) {
            glass.palette.colorScheme = light ? Theme.DarkOnLight : Theme.LightOnDark
            compare(glass.light, light, "the glass follows its palette's scheme")
        }
        // The window as drawn (the glass blends with what is under it), read in the panel's
        // own coordinates.
        function shot() {
            waitForRendering(root)
            wait(100)
            let img = grabImage(root)
            let ox = bar.x, oy = bar.y
            return {
                red: function (x, y) { return img.red(ox + x, oy + y) },
                green: function (x, y) { return img.green(ox + x, oy + y) },
                blue: function (x, y) { return img.blue(ox + x, oy + y) }
            }
        }
        function luma(img, x, y) {
            return 0.299 * img.red(x, y) + 0.587 * img.green(x, y) + 0.114 * img.blue(x, y)
        }
        // The panel at its rest place, a step for the live capture to catch up.
        function rest(y) {
            bar.y = y
            wait(100)
        }

        function init() {
            glass.contrast = 0
            scheme(false)
            rest(360)
        }

        function test_0_backend() {
            console.log("Glass test on graphics API", GraphicsInfo.api)
        }

        function test_native_parts() {
            let all = walk(glass, [])
            for (let i = 0; i < all.length; ++i) {
                verify(String(all[i]).indexOf("MultiEffect") < 0, "no MultiEffect: " + all[i])
                if (all[i] instanceof Image)
                    verify(String(all[i].source).indexOf("qrc:/qt/qml/Sailfish") !== 0,
                           "no Keel file: " + all[i].source)
            }
            let capture = find(ShaderEffectSource)
            verify(capture, "a ShaderEffectSource")
            compare(capture.sourceItem, page, "it captures the page")
            verify(capture.live, "live")
            verify(capture.visible, "drawn (zero-sized), so the filters get its texture")
            compare(capture.width, 0)
            let blurred = find(FilteredImage)
            verify(blurred, "a FilteredImage")
            compare(blurred.sourceItem, capture, "over the capture")
            verify(find(PanelBackground), "the panel's tint")
        }

        function test_filter_follows_scheme() {
            let blurred = find(FilteredImage)
            scheme(false)
            compare(blurred.filters.length, 1)
            compare(blurred.filters[0], Filters.glassBlurDark, "dark: glassBlurDark")
            scheme(true)
            compare(blurred.filters[0], Filters.glassBlurLight, "light: glassBlurLight")
            glass.contrast = -0.5
            compare(blurred.filters.length, 2, "contrast below 0: one blur more")
            compare(blurred.filters[0], Filters.glassBlurLight)
        }

        function test_grain() {
            let tile = grain()
            verify(tile, "Silica's pattern tile, image://theme/graphic-shader-texture")
            tryCompare(tile, "status", Image.Ready, 3000, "it loads")
            compare(tile.fillMode, Image.Tile)
            compare(tile.opacity, 0.1, "at 10 %")
            // Over the green (one colour, so the blur is flat), the pixels vary with the tile,
            // and are flat without it.
            rest(80)
            let spread = function (img) {
                let lo = 255, hi = 0
                for (let y = 20; y < 52; ++y)
                    for (let x = 100; x < 132; ++x) {
                        lo = Math.min(lo, img.green(x, y))
                        hi = Math.max(hi, img.green(x, y))
                    }
                return hi - lo
            }
            let grained = spread(shot())
            tile.visible = false
            let flat = spread(shot())
            tile.visible = true
            verify(grained > flat, "grain: " + grained + " levels, without it " + flat)
        }

        function test_follows_panel() {
            let capture = find(ShaderEffectSource)
            let margin = 2 * Theme.paddingLarge
            compare(capture.sourceRect, Qt.rect(0, 360 - margin, 320, 80 + margin), "the panel's rect, a margin above")
            rest(80)
            compare(capture.sourceRect, Qt.rect(0, 80 - margin, 320, 80 + margin), "moved with the panel")
            bar.x = 40
            compare(capture.sourceRect.x, 40, "and sideways")
            bar.x = 0
            gpuOnly()
            let hue = function (img, x, main, what) {
                let c = { r: img.red(x, 40), g: img.green(x, 40), b: img.blue(x, 40) }
                let others = Object.keys(c).filter(function (k) { return k !== main })
                verify(c[main] > 60 && c[main] > c[others[0]] + 30 && c[main] > c[others[1]] + 30,
                       what + ": " + JSON.stringify(c))
            }
            for (let light = 0; light < 2; ++light) {
                scheme(light === 1)
                let name = light ? "light, " : "dark, "
                rest(80)
                hue(shot(), 160, "g", name + "over the green: green")
                rest(360)
                let img = shot()
                hue(img, 40, "r", name + "back over the red: red")
                hue(img, 280, "b", name + "over the blue: blue")
            }
        }

        function test_blurred() {
            gpuOnly()
            for (let light = 0; light < 2; ++light) {
                scheme(light === 1)
                let name = light ? "light: " : "dark: "
                let img = shot()
                let steepest = 0
                for (let x = 100; x < 220; ++x)
                    steepest = Math.max(steepest, Math.abs(img.red(x + 1, 40) - img.red(x, 40)),
                                        Math.abs(img.blue(x + 1, 40) - img.blue(x, 40)))
                verify(steepest < 24, name + "no sharp edge at x = 160, steepest step " + steepest)
                verify(Math.abs(img.blue(150, 40) - img.blue(120, 40)) > 10
                       && Math.abs(img.red(170, 40) - img.red(200, 40)) > 10,
                       name + "the colours mix across the edge")
            }
        }

        function test_tinted_by_scheme() {
            gpuOnly()
            scheme(false)
            let dark = shot()
            scheme(true)
            let light = shot()
            // Over the red: darker than the page when dark, lighter when light.
            let page = 0.299 * 255
            verify(luma(dark, 40, 40) < page, "dark: darker than the page (" + luma(dark, 40, 40) + " < " + page + ")")
            verify(luma(light, 40, 40) > page, "light: lighter than the page (" + luma(light, 40, 40) + " > " + page + ")")
            for (let x = 40; x <= 280; x += 240) { // the red, the blue
                let d = luma(dark, x, 40), l = luma(light, x, 40)
                verify(l - d > 60, "light over dark at x " + x + ": " + l + " vs " + d)
            }
            verify(dark.red(40, 40) > dark.blue(40, 40) && light.red(40, 40) > light.blue(40, 40),
                   "still the page's colour under the tone")
        }
    }
}
