// tst_sheet: Sheet.qml (the menu, a site's list): the quick actions stay under the rows, a long
// list makes only the rows in view and opens at the one chosen, a tap acts and closes.
import QtQuick
import QtTest 1.0
import Sailfish.Silica 1.0
import "../../qml/components"

Item {
    id: root
    width: 540
    height: 960

    SilicaControl { id: pageStack } // whose palette the sheet reads

    Sheet { id: sheet }

    TestCase {
        name: "Sheet"
        when: windowShown

        function find(item, test, out) {
            for (let i = 0; i < item.children.length; ++i) {
                if (test(item.children[i])) out.push(item.children[i])
                find(item.children[i], test, out)
            }
            return out
        }
        function labels(text) {
            return find(sheet, function (i) { return i instanceof Label && (text === undefined || i.text === text) && i.visible }, [])
        }
        function footOf(item) { return item.mapToItem(root, 0, item.height).y }
        function cleanup() { sheet.close(); wait(300) }

        function test_quick_actions_under_rows() {
            sheet.open("", [{ text: "One" }, { text: "Two" }], [{ icon: "image://theme/icon-m-refresh", action: function () {} }])
            wait(400)
            let quick = find(sheet, function (i) { return i instanceof IconButton && i.visible }, [])
            compare(quick.length, 1)
            let line = find(sheet, function (i) { return i instanceof Separator && i.visible }, [])
            compare(line.length, 1)
            verify(footOf(labels("Two")[0]) < footOf(line[0]), "the line under the rows")
            verify(footOf(line[0]) < footOf(quick[0]), "the quick actions under the line")
            verify(footOf(quick[0]) <= root.height, "on the screen")
        }

        function test_long_list() {
            let rows = [], picked = -1
            for (let i = 0; i < 250; ++i)
                rows.push({ text: "Country " + i, highlighted: i === 180, action: function () { picked = i } })
            sheet.open("Country", rows, [], { at: 180 })
            wait(400)
            verify(labels().length < 60, "only the rows in view: " + labels().length)
            let row = labels("Country 180")
            compare(row.length, 1, "the one chosen is in view")
            verify(footOf(row[0]) > 0 && footOf(row[0]) < root.height)
            mouseClick(row[0])
            compare(picked, 180)
            verify(!sheet.opened)
        }

        function test_double_tap() { // its second tap, on the sheet that just came, does nothing
            let taps = 0
            sheet.open("", [{ text: "One", action: function () { taps++ } }])
            wait(220)
            mouseClick(labels("One")[0])
            compare(taps, 0)
            verify(sheet.opened)
            wait(300)
            mouseClick(labels("One")[0])
            compare(taps, 1)
        }

        function test_plain_text() { // a site's words are never markup
            sheet.open("<b>a</b>", [{ text: "<i>b</i>" }])
            wait(400)
            compare(labels("<b>a</b>")[0].textFormat, Text.PlainText)
            compare(labels("<i>b</i>")[0].textFormat, Text.PlainText)
        }
    }
}
