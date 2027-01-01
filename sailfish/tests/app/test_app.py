"""Fuyo as a hand uses it: its own screens (the bar, the menu, the tabs, the cover...)."""
import time

from harness import Case, H, W


class Bar(Case):
    def setUp(self):
        self.app.js(f"browser.web.url = '{self.app.site}index.html'")
        self.app.loaded("index.html")
        self.app.js(f"browser.web.url = '{self.app.site}two.html'")
        self.app.loaded("two.html")

    def bar(self):
        icons = [i for i in self.app.do("items") if "icon" in i and i["y"] > H - 160]
        return [i["icon"].split("?")[0] for i in sorted(icons, key=lambda i: i["x"]) if "texture" not in i["icon"]]

    def test_order(self):
        self.app.tap_on("icon-m-back")
        self.app.loaded("index.html")
        self.app.shot("bar")
        order = [i for i in self.bar() if i in ("icon-m-tabs", "icon-m-back", "icon-m-forward", "icon-m-menu")]
        self.assertEqual(order[-3:], ["icon-m-back", "icon-m-forward", "icon-m-menu"])
        self.assertLess(self.app.find("icon-m-back")[0], W / 2)
        self.assertGreater(self.app.find("icon-m-forward")[0], W / 2)

    def test_no_next_without_one(self):
        self.assertNotIn("icon-m-forward", self.bar())

    def test_back_twice(self):  # the second tap does nothing: no forward, no site sheet
        x, y = self.app.find("icon-m-back")
        self.app.tap(x, y)
        self.app.loaded("index.html")
        self.app.tap(x, y)
        self.assertEqual(self.url(), "index.html")
        self.assertNotIn("Site settings", self.app.seen())

    def test_swipes(self):
        y = H - 75
        self.app.do(f"drag 300 {y} 700 {y}")
        self.app.loaded("index.html")
        self.app.do(f"drag 700 {y} 300 {y}")
        self.app.loaded("two.html")
        self.app.do(f"drag 300 {y} 700 {y} up")  # slid off the bar: given up
        time.sleep(1)
        self.assertEqual(self.url(), "two.html")

    def test_hides_and_comes_back(self):
        self.app.do("drag 500 1800 500 600")
        self.app.until(lambda: self.app.js("browser.barShown") is False, "the bar hides on a scroll down")
        def still():  # the swipe's own run is over: it would hide the bar again
            y = self.app.page("scrollY")
            time.sleep(0.3)
            return self.app.page("scrollY") == y
        self.app.until(still, "the page comes to rest")
        self.app.js(f"openTab('{self.app.site}index.html', true)")
        self.app.until(lambda: self.app.js("browser.barShown") is True, "a tab opened behind shows the bar")


class Still(Case):
    """Nothing moves: nothing is drawn. A window that draws for ever costs the battery, and makes each
    picture of a scroll wait behind it (Keel before 36.20: a hidden glass asked for frame after frame)."""
    options = {"rules": ";qt.scenegraph.time.renderloop=true"}

    def frames(self, state):
        time.sleep(1.5)
        self.app.log.clear()
        time.sleep(2)
        drawn = sum("frame rendered" in line for line in self.app.log)
        self.assertLess(drawn, 10, f"frames in 2 s, {state}")

    def test_still(self):
        self.app.js("browser.barShown = true")
        self.frames("the bar shown")
        self.app.js("browser.barShown = false")
        self.frames("the bar hidden")


class Menu(Case):
    def tearDown(self):
        if "History" in self.app.seen():
            self.app.tap(500, 200)
        super().tearDown()

    def test_rows(self):
        self.app.tap_on("icon-m-menu")
        seen = self.app.seen()
        self.app.shot("menu")
        for row in ("Find in page", "Bookmarks", "History", "Settings"):
            self.assertIn(row, seen)
        self.assertNotIn("New tab", seen)
        foot = [i["icon"] for i in self.app.do("items") if "icon" in i and i["y"] > self.app.find("Settings")[1] + 60]
        self.assertTrue({"icon-m-refresh", "icon-m-share"} <= set(foot), foot)

    def test_double_tap(self):  # the second tap falls on the sheet that just came
        x, y = self.app.find("icon-m-menu")
        self.app.tap(x, y, wait=0.05)
        self.app.tap(x, y)
        self.assertIn("History", self.app.seen())
        self.assertEqual(self.app.js("pageStack.depth"), 1)


class Lists(Case):
    def test_choice(self):
        self.app.tap(*self.app.middle("a"), wait=1)
        self.app.shot("list")
        seen = self.app.seen()
        self.assertIn("Account type", seen)
        self.assertIn("App developer", seen)
        self.app.tap_on("App developer")
        self.assertEqual(self.app.page("[a.selectedIndex, log.join()]"), [1, "a:input:1,a:change:1"])

    def test_long_list(self):  # opened at its choice; a touch outside changes nothing
        self.app.tap(*self.app.middle("c"), wait=1)
        self.assertIn("Country 180", self.app.seen())
        self.app.tap(500, 60)
        self.assertEqual(self.app.page("c.selectedIndex"), 180)

    def test_out_of_reach(self):  # the site's own scripts have no way to the sheet, the passwords...
        self.assertEqual(self.app.page("[typeof external.extra, typeof window._fuyoPick, typeof window.qt]"), ["undefined"] * 3)


class Selection(Case):
    def chosen(self):
        return self.app.page("getSelection().toString()")

    def handles(self):
        return [(i["x"], i["y"]) for i in self.app.do("items") if i.get("icon", "").startswith("icon-m-textselection")]

    def select(self):
        x, y, width = self.app.page("(function () { var r = document.createRange(), t = p.firstChild, i = t.data.indexOf('account');"
                                    " r.setStart(t, i); r.setEnd(t, i + 7); r = r.getBoundingClientRect();"
                                    " return [r.x + r.width / 2, r.y + r.height / 2, innerWidth] })()")
        self.app.do(f"hold {x * W / width} {y * W / width + self.app.js('browser.notch')}")
        self.app.until(lambda: self.chosen() == "account" and len(self.handles()) == 2, "a word chosen, with its handles")
        time.sleep(0.5)

    def test_toolbar(self):
        self.select()
        self.app.shot("selection")
        seen = self.app.seen()
        for label in ("Copy", "Select all", "Share"):
            self.assertIn(label, seen)
        for label in ("Search", "Clear", "Paste"):
            self.assertNotIn(label, seen)
        self.app.tap_on("Copy")
        self.assertEqual(self.app.js("Clipboard.text"), "account")

    def test_handles(self):  # a finger in the middle of the handle drawn
        self.select()
        start, end = sorted(self.handles())
        self.app.do(f"drag {end[0]} {end[1]} {end[0] + 160} {end[1]}")
        time.sleep(0.8)
        self.assertGreater(len(self.chosen()), len("account"))
        start = sorted(self.handles())[0]
        longer = self.chosen()
        self.app.do(f"drag {start[0]} {start[1]} {start[0] - 160} {start[1]}")
        time.sleep(0.8)
        self.assertTrue(self.chosen().endswith(longer) and self.chosen() != longer, self.chosen())

    def test_tap_away(self):
        self.select()
        self.app.tap(900, 1700)
        self.assertEqual(self.chosen(), "")
        self.assertNotIn("Copy", self.app.seen())


class Questions(Case):
    """What a site asks: its name on it, one at a time, only from the tab in view."""

    def setUp(self):
        self.host = self.app.site.split("/")[2]
        self.app.js(f"openTab('{self.app.site}index.html')")
        self.app.loaded("index.html")

    def later(self, script, wait=1.2):  # not within page(): a dialog holds the page's answer
        self.app.page(f"setTimeout(function () {{ {script} }}, 100), 1")
        time.sleep(wait)

    def test_who_asks(self):
        self.later("window.said = confirm('Enter your <b>code</b>')")
        self.app.shot("question")
        self.assertIn(f"{self.host}\nEnter your <b>code</b>", self.app.seen())
        self.app.tap_on("OK")
        self.assertIs(self.app.page("window.said"), True)

    def test_dismissed(self):
        self.later("window.said = confirm('Sure?')")
        self.app.tap(500, 60)
        self.assertIs(self.app.page("window.said"), False)

    def test_tap_on_its_way(self):  # a question that comes under the finger takes no answer
        self.later("window.said = confirm('Quick?')")
        x, y = self.app.find("OK")
        self.app.tap(500, 60)
        self.app.page("window.said = 0, setTimeout(function () { window.said = confirm('Quick?') }, 100), 1")
        self.app.until(lambda: self.app.js("!!browser._asking"), "the question")
        self.app.tap(x, y, wait=0.1)
        self.assertTrue(self.app.js("!!browser._asking"))
        time.sleep(1)
        self.app.tap_on("Cancel")
        self.assertIs(self.app.page("window.said"), False)

    def test_one_at_a_time(self):
        self.app.js("(function () { browser.ask('First?', [{ text: 'Yes 1', action: function () {} }], null);"
                    " browser.ask('Second?', [{ text: 'Yes 2', action: function () {} }], null) })()")
        time.sleep(1)
        self.assertIn("First?", self.app.seen())
        self.assertNotIn("Second?", self.app.seen())
        self.app.tap_on("Yes 1", wait=1.2)
        self.assertIn("Second?", self.app.seen())
        self.app.tap_on("Yes 2", wait=1)
        self.assertFalse(self.app.js("!!browser._asking"))

    def test_hidden_tab_waits(self):
        first = self.app.js("current")
        self.app.page("setTimeout(function () { window.said = confirm('From behind?') }, 1500), 1")
        self.app.js(f"openTab('{self.app.site}two.html')")
        time.sleep(3)
        self.assertFalse(self.app.js("!!browser._asking"))
        self.app.js(f"current = {first}")
        self.app.until(lambda: f"{self.host}\nFrom behind?" in self.app.seen(), "asked once its tab is shown")
        time.sleep(0.6)
        self.app.tap_on("OK")

    def test_other_app(self):  # nothing opens before the yes
        self.later("location.href = 'fuyo-test-nothing:hello'")
        self.assertFalse(self.app.js("!!browser._asking"))  # not without a touch
        self.app.page("(p.innerHTML = '<a id=caller href=fuyo-test-nothing:hello>call</a>', 1)")
        self.app.tap(*self.app.middle("caller"), wait=1.5)
        self.assertIn(f"{self.host} wants to open another app:\nfuyo-test-nothing:hello", self.app.seen())
        self.app.tap_on("Cancel")
        self.assertEqual(self.url(), "index.html")

    def test_title_is_text(self):  # a page's title is words, never markup
        self.app.page("document.title = '<b>Bold</b><img src=\\'" + self.app.site + "x.png\\'>', 1")
        self.app.js("pageStack.push(Qt.resolvedUrl('pages/HistoryPage.qml'), {}, 1)")
        time.sleep(1)
        self.assertEqual(self.app.js("app._defaultLabelFormat"), 0)
        self.app.js("pageStack.pop(undefined, 1)")
        time.sleep(1)

    def test_site_in_the_bar(self):  # whose page it is, not what the address says before the "@"
        self.app.js(f"browser.web.url = 'http://bank.example@{self.host}/two.html'")
        self.app.until(lambda: self.app.js("browser.web.title") == "Two", "the page")
        time.sleep(1)
        self.assertIn(self.host, self.app.seen())
        self.assertFalse([t for t in self.app.seen() if t.startswith("bank.example")])
        self.app.js(f"browser.web.url = '{self.app.site}index.html'")
        self.app.loaded("index.html")


class Tabs(Case):
    def test_page(self):
        self.app.js(f"openTab('{self.app.site}two.html', true)")
        self.app.tap(75, H - 75, wait=1.5)
        self.app.js("pageStack.currentPage.allowedOrientations = 1")
        self.app.until(lambda: self.app.js("pageStack.currentPage.isPortrait"), "the tabs turn to portrait")
        time.sleep(1)
        self.app.shot("tabs")
        icons = {i["icon"] for i in self.app.do("items") if "icon" in i and i["y"] > H - 160}
        self.assertIn("icon-m-tab-new", icons)
        self.assertNotIn("icon-m-menu", icons)
        self.app.js("pageStack.pop()")
        time.sleep(1)

    def test_swiped_away(self):  # as a cover on the home screen: half its width at most, then it fades where it is
        self.app.js("(function () { while (tabs.count > 1) closeTab(tabs.count - 1) })()")
        self.app.js(f"openTab('{self.app.site}two.html', true, true)")
        self.app.tap(75, H - 75, wait=1.5)
        self.app.js("pageStack.currentPage.allowedOrientations = 1")
        self.app.until(lambda: self.app.js("pageStack.currentPage.isPortrait"), "the tabs turn to portrait")
        time.sleep(1)
        # The second card; each of its moves goes to the log.
        x, y, width, height = self.app.js("""(function () {
            function grid(item) {
                if (item.itemAtIndex) return item;
                for (var i = 0; i < item.children.length; ++i) { var g = grid(item.children[i]); if (g) return g; }
                return null; }
            var card = grid(pageStack.currentPage).itemAtIndex(1).children[0];
            function told() { console.warn('PAGE ' + JSON.stringify([card.x, card.y, card.opacity])); }
            card.xChanged.connect(told); card.yChanged.connect(told); card.opacityChanged.connect(told);
            var at = card.mapToItem(null, card.width / 2, card.height / 2);
            return [at.x, at.y, card.width, card.height]; })()""")

        def moves(to):
            while not self.app.logged.empty():
                self.app.logged.get()
            self.app.do(f"drag {x + width / 2 - 20} {y} {to} {y}")
            time.sleep(0.6)
            seen = []
            while not self.app.logged.empty():
                seen.append(self.app.logged.get())
            return seen
        back = moves(x + width / 2 - 20 - width / 4)  # not far enough: it comes back
        self.assertEqual(back[-1], [0, 0, 1])
        self.assertEqual(self.app.js("tabs.count"), 2)
        away = moves(20)
        self.assertEqual(min(m[0] for m in away), -width / 2)
        self.assertEqual(away[-1][0], -width / 2)
        self.assertAlmostEqual(away[-1][1], height / 4, delta=2)
        self.assertLess(away[-1][2], 0.05)
        self.assertEqual(self.app.js("tabs.count"), 1)
        self.app.js("pageStack.pop()")
        time.sleep(1)

    def test_closed_while_asked(self):  # a page's answer to a script comes after its tab is closed: Fuyo goes on
        for i in range(8):
            self.app.open(f"two.html?c{i}")
            self.app.js("(function () { for (var i = 0; i < 20; ++i) browser.web.runJavaScript('1', 0, function () { });"
                        " closeTab(current); })()")
            time.sleep(0.3)
        self.assertEqual(self.app.js("!!browser.web"), True)

    def test_restored(self):  # a restored tab costs next to nothing until it is shown
        views = "(function () { var n = 0; for (var i = 0; i < tabs.count; ++i) if (browser.view(i)) ++n; return n })()"
        for i in range(10):
            self.app.js(f"openTab('{self.app.site}two.html?{i}', true, true)")
        before = self.app.js(views)
        count = self.app.js("tabs.count")
        self.app.stop()
        self.app.start(None)
        self.assertEqual(self.app.js("tabs.count"), count)
        self.assertEqual(self.app.js(views), 1, f"{before} before")
        memory = self.app.memory()
        for i in range(20):
            self.app.js(f"openTab('{self.app.site}two.html?b{i}', true, true)")
        time.sleep(4)
        self.assertLess(self.app.memory() - memory, 40)  # 20 tabs; it was 290 MB
        self.app.js("current = 3")  # shown: its page comes
        self.app.until(lambda: self.app.js("!!browser.web && browser.web.title") == "Two", "a restored tab loads once shown")
        self.assertEqual(self.app.js(views), 2)

    def test_few_stay_loaded(self):  # the current tab and the 3 seen before it
        first = self.app.js("tabs.count")
        for i in range(7):
            self.app.js(f"openTab('{self.app.site}two.html?f{i}')")
            time.sleep(1)
        self.app.js(f"openTab('{self.app.site}two.html?behind', true)")
        time.sleep(3)
        gone = [self.app.js(f"browser.view({first + i}).lifecycleState === 2") for i in range(8)]
        self.assertEqual(gone, [True] * 3 + [False] * 5)

    def test_resting(self):  # a tab long out of sight gives its pictures back, and loads again when shown
        first = self.app.js("current")
        for i in range(5):
            self.app.js(f"openTab('{self.app.site}two.html?r{i}')")
            time.sleep(1)
        time.sleep(2)
        full = self.app.memory()
        self.app.js(f"(function () {{ for (var i = {first} + 1; i < tabs.count - 1; ++i) if (browser.view(i)) browser.view(i)._resting = true }})()")
        time.sleep(3)
        self.assertLess(self.app.memory(), full - 40)
        self.app.js("current = tabs.count - 2")
        self.app.until(lambda: self.app.page("document.title") == "Two", "a resting tab comes back")


class Scheme(Case):
    """Light or dark, as the settings say, on the page already open."""

    def told(self):
        return "dark" if self.app.page("matchMedia('(prefers-color-scheme: dark)').matches") else "light"

    def forced(self):
        return self.app.js("browser.web.settings.forceDarkMode")

    def test_choice(self):
        for scheme, told, forced in (("dark", "dark", False), ("light", "light", False), ("forced", "dark", True), ("light", "light", False)):
            self.app.js(f"store.set('scheme', '{scheme}')")
            self.app.until(lambda told=told: self.told() == told, f"{scheme}: the page told {told}")
            self.assertEqual(self.forced(), forced)
        self.app.js("Application.styleHints.colorScheme = Qt.ColorScheme.Dark")  # as Silica, when the ambience changes
        time.sleep(1)
        self.assertEqual(self.told(), "light")
        self.app.js("store.set('scheme', 'ambience')")
        ambience = "dark" if self.app.js("Theme.colorScheme === Theme.LightOnDark") else "light"
        self.app.until(lambda: self.told() == ambience, "back to the ambience's")

    def test_setting(self):
        self.app.js("store.set('scheme', 'ambience')")
        self.app.js("pageStack.push(Qt.resolvedUrl('pages/SettingsPage.qml'), {}, 1)")
        time.sleep(1)
        self.app.js("pageStack.currentPage.allowedOrientations = 1")
        time.sleep(1)
        self.app.do("drag 500 1900 500 900")
        time.sleep(1.5)
        self.app.shot("settings")
        self.assertIn("Preferred colour scheme", self.app.seen())
        self.assertIn("Match ambience", self.app.seen())
        self.app.js("pageStack.pop(undefined, 1)")
        time.sleep(1)


class About(Case):
    def test_page(self):  # from the settings' pulley: the versions, a project's site in a tab
        self.app.js("pageStack.push(Qt.resolvedUrl('pages/SettingsPage.qml'), {}, 1)")
        time.sleep(1)
        self.app.js("pageStack.currentPage.allowedOrientations = 1")
        time.sleep(1)
        self.app.do("drag 500 500 500 1300")
        time.sleep(1)
        self.app.shot("settings-menu")
        self.app.tap_on("About Fuyō", wait=1.5)
        self.app.js("pageStack.currentPage.allowedOrientations = 1")
        time.sleep(1)
        seen = self.app.seen()
        for part in ("version", "chromium", "qt"):
            self.assertRegex(self.app.js(f"engine.{part}"), r"^\d+\.\d+")
            self.assertIn(self.app.js(f"engine.{part}"), seen)
        self.assertIn("Chromium " + self.app.js("engine.security"), seen)
        self.app.until(lambda: self.app.js("pageStack.currentPage.icon.status") == 1, "the icon")  # Image.Ready
        self.app.shot("about")
        self.app.js("pageStack.currentPage.show(browser.web.url.toString())")
        self.app.until(lambda: self.app.js("tabs.count") == 2, "a new tab")
        self.assertEqual(self.app.js("pageStack.depth"), 1)


class Cover(Case):
    page = "two.html"

    def test_cover(self):
        self.app.until(lambda: self.app.js("tab.thumb") != "", "the page's picture")
        self.app.js("(function () { var card = Qt.createQmlObject('import QtQuick; Rectangle { color: \"#181410\"; z: 1000;"
                    " width: Screen.width; height: Screen.height }', app.contentItem);"
                    " Qt.createComponent('cover/CoverPage.qml').createObject(card) })()")
        time.sleep(1)
        self.app.shot("cover")
        seen = self.app.seen()
        self.assertIn("127.0.0.1:" + self.app.site.split(":")[2][:-1], seen)
        self.assertIn("Two", seen)
