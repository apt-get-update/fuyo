"""Pages: loading, links and windows, the address field, find in page, zoom, scrolls, drawing."""
import json
import time

from harness import A, B, Case, H, SA, W


class Load(Case):
    page = A + "one"

    @classmethod
    def prepare(cls):
        cls.net.page("/one", "<title>One</title><h1>One</h1>")
        cls.net.page("/two", "<title>Two!</title><h1>Two</h1>")
        cls.net.page("/gone", "<title>Not here</title><h1>Gone away</h1>", status=404)

    def status(self):
        return self.app.js("[browser.web.loading, browser.web.loadProgress, browser.web.title]")

    def test_page(self):
        self.app.go(A + "one")
        self.assertEqual(self.status(), [False, 100, "One"])
        self.assertEqual(self.app.page("document.body.textContent.trim()"), "One")
        self.assertIn("a.test", self.app.seen())

    def test_no_such_site(self):  # the engine's own page says why (no network here but the PC itself)
        self.app.go("http://nowhere.test/")
        self.app.until(lambda: "ERR_INTERNET_DISCONNECTED" in self.app.page("document.body.innerText"), "why")

    def test_no_answer(self):
        self.app.go("http://a.test:81/")
        self.app.until(lambda: "ERR_CONNECTION_REFUSED" in self.app.page("document.body.innerText"), "refused, said so")
        self.assertIn("a.test", self.app.page("document.body.innerText"))

    def test_site_error_page(self):  # the site's own 404 is a page like another
        self.app.go(A + "gone")
        self.assertEqual(self.app.page("document.body.innerText.trim()"), "Gone away")

    def test_reload(self):
        self.app.go(A + "one")
        before = len(self.net.asked("/one"))
        self.app.tap_on("icon-m-menu", wait=1)
        self.app.tap_on("icon-m-refresh")
        self.app.until(lambda: len(self.net.asked("/one")) == before + 1, "asked again")
        self.app.loaded(A + "one")

    def test_stop(self):  # the bar's button, there while the page loads; the line above it grows
        self.app.go(A + "one")
        self.net.slow("/slow", first="<title>Slow</title><h1>Slow</h1>")
        self.app.go(A + "slow", load=False)
        self.app.until(lambda: self.app.js("browser.web.loading && browser.web.loadProgress > 0"), "it loads")
        self.assertLess(self.app.js("browser.web.loadProgress"), 100)
        time.sleep(0.5)
        self.app.tap_on("icon-m-reset")
        self.app.until(lambda: not self.app.js("browser.web.loading"), "stopped")
        self.app.until(lambda: "/slow" in self.net.left, "the site's reader went away")
        self.app.until(lambda: "icon-m-reset" not in [i.split("?")[0] for i in self.app.seen("icon")], "the button folds")

    def test_redirect(self):
        self.net.page("/moved", status=302, Location=B + "two")
        self.app.js(f"browser.web.url = '{A}moved'")
        self.app.loaded(B + "two")

    def test_back_and_forward(self):  # through an address the page's own script made, by a touch
        self.net.page("/one-page", "<title>App</title><button id=b style='font-size:40px' onclick=\"history.pushState(1, '', '/one-page#a')\">go")
        self.app.open(A + "one-page")
        self.app.touch("b")
        self.app.until(lambda: self.url() == "one-page#a", "the address follows the page's script")
        self.app.go(A + "two")
        self.app.tap_on("icon-m-back")
        self.app.loaded(A + "one-page#a")
        self.app.tap_on("icon-m-back")
        self.app.loaded(A + "one-page")
        self.app.tap_on("icon-m-forward")
        self.app.loaded(A + "one-page#a")
        self.app.alone()

    def test_utf8_title(self):
        self.net.page("/日本", "<title>扶揺 été 🦅</title>")
        self.net.pages["/%E6%97%A5%E6%9C%AC"] = self.net.pages["/日本"]
        self.app.js(f"browser.web.url = '{A}日本'")
        self.app.until(lambda: self.app.js("browser.web.title") == "扶揺 été 🦅", "its title")

    def test_plain_text_and_json(self):  # shown, not downloaded
        for kind, body in (("text/plain", "just words"), ("application/json", '{"a": 1}')):
            self.net.page("/raw", body, Content_Type=kind)
            self.app.go(A + "raw")
            self.assertIn(body, self.app.page("document.body.innerText"))
            self.app.go(A + "one")

    def test_picture(self):  # a picture alone, at its address
        self.app.go(A + "red.png")
        self.assertEqual(self.app.page("[document.images[0].naturalWidth, document.contentType]"), [64, "image/png"])


class Links(Case):
    page = A + "links"

    @classmethod
    def prepare(cls):
        cls.net.page("/links", """<title>Links</title><style>a,button{display:block;font-size:24px;margin:24px}</style>
            <a id=plain href=/target>plain</a><a id=blank href=/target target=_blank>blank</a>
            <a id=op href=/target target=_blank rel=opener>opener</a>
            <button id=win onclick="window.w = window.open('/target')">window.open</button>
            <button id=late onclick="setTimeout(() => window.w = window.open('/target'), 300)">later</button>
            <button id=pop onclick="window.w = window.open('/target', 'p', 'width=300,height=300')">popup</button>
            <a id=anchor href=#foot>anchor</a><div style=height:3000px></div><p id=foot>foot""")
        cls.net.page("/target", "<title>Target</title><p>target")

    def setUp(self):
        self.app.alone()
        self.app.go(A + "links")
        self.count = self.app.js("tabs.count")

    def new_tab(self):
        self.app.until(lambda: self.app.js("tabs.count") == self.count + 1, "a tab more")
        self.app.loaded(A + "target")
        self.assertEqual(self.app.page("document.title"), "Target")

    def test_plain(self):
        self.app.touch("plain")
        self.app.loaded(A + "target")
        self.assertEqual(self.app.js("tabs.count"), self.count)

    def test_referrer(self):
        self.app.touch("plain")
        self.app.loaded(A + "target")
        self.assertEqual(self.net.asked("/target")[-1].headers["Referer"], A + "links")

    def test_blank(self):
        self.app.touch("blank")
        self.new_tab()
        self.assertIsNone(self.app.page("window.opener"))

    def test_blank_with_opener(self):
        self.app.touch("op")
        self.new_tab()
        self.assertEqual(self.app.page("window.opener.document.title"), "Links")

    def test_window_open(self):
        self.app.touch("win")
        self.new_tab()
        self.app.js("current = 0")
        self.app.says("w.document.title", "Target")
        self.app.page("w.close(), 1")

    def test_popup(self):  # a window with a size: a tab, here
        self.app.touch("pop")
        self.new_tab()

    def test_window_open_soon_after_a_touch(self):
        self.app.touch("late")
        self.new_tab()

    def test_window_open_without_a_touch(self):
        self.app.page("window.w = window.open('/target'), 1")
        time.sleep(1.5)
        self.assertEqual(self.app.js("tabs.count"), self.count)
        self.assertIsNone(self.app.page("w"))

    def test_window_open_allowed(self):  # the site's own setting
        self.app.js(f"store.setSiteOption('{A}', 'wa_js_open_windows', 1)")
        self.app.until(lambda: self.app.js("browser.web.settings.javascriptCanOpenWindows"), "the setting")
        try:
            self.app.page("window.open('/target'), 1")
            self.new_tab()
        finally:
            self.app.js(f"store.setSiteOption('{A}', 'wa_js_open_windows', 0)")

    def test_anchor(self):
        self.app.touch("anchor")
        self.app.until(lambda: self.url() == "links#foot", "the address")
        self.app.until(lambda: self.app.page("scrollY") > 1500, "scrolled there")

    def test_from_another_app(self):  # over D-Bus: a tab, shown; only web pages and files
        self.app.tell('call openUrl [["%starget"]]' % A)
        self.new_tab()
        self.app.tell('call openUrl [["javascript:alert(1)", "tel:123"]]')
        self.app.until(lambda: any("not opened: tel:123" in line for line in self.app.log), "refused")
        self.assertEqual(self.app.js("tabs.count"), self.count + 1)


class Address(Case):
    page = A + "one"

    @classmethod
    def prepare(cls):
        cls.net.page("/one", "<title>One</title>")
        cls.net.page("/dial", "<title>The dial</title>")
        cls.net.page("search.test/find", "<title>Found</title>")
        cls.net.answer("search.test/suggest", lambda r: (
            200, {"Content-Type": "application/x-suggestions+json"}, json.dumps(["kyo", ["kyoto", "kyoto tower"]]).encode()))
        cls.net.page("/engine", "<title>Engine</title><link rel=search type=application/opensearchdescription+xml title=Mock href=/os.xml>")
        cls.net.page("/os.xml", """<?xml version="1.0"?><OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">
            <ShortName>Mock</ShortName><Description>Mock</Description>
            <Url type="text/html" template="http://a.test/one?q={searchTerms}"/></OpenSearchDescription>""",
                     Content_Type="application/opensearchdescription+xml")

    def setUp(self):
        self.app.alone()
        self.app.js("store.saveEngine('SearXNG', 'SearXNG', 'http://search.test/find?q=%s', 's', 'http://search.test/suggest?q=%s')")
        self.app.go(A + "one")

    def tearDown(self):
        self.app.do("keyboard 0")
        super().tearDown()

    def field(self):
        self.app.tap_on("a.test")
        self.app.until(lambda: self.app.do("ime")["enabled"], "the field")
        time.sleep(0.5)
        self.app.key("Backspace")  # all of it chosen

    def enter(self, words):
        self.field()
        self.app.text(words)
        time.sleep(0.3)
        self.app.key("Return")

    def test_address(self):
        self.enter("a.test/one?x=1")  # no scheme: https
        self.app.loaded(SA + "one?x=1")
        self.assertIn("icon-s-outline-secure", [i.split("?")[0] for i in self.app.seen("icon")])

    def test_http(self):  # shown as not encrypted
        self.enter(A + "one?y=1")
        self.app.loaded(A + "one?y=1")
        self.assertIn("icon-s-filled-warning", [i.split("?")[0] for i in self.app.seen("icon")])

    def test_search(self):
        self.enter("kyoto & co été")
        self.app.until(lambda: self.app.js("browser.web.title") == "Found", "the engine's page")
        self.assertEqual(self.net.asked("/find")[-1].query, "q=kyoto%20%26%20co%20%C3%A9t%C3%A9")

    def test_suggestions(self):
        self.field()
        self.app.text("kyo")
        self.app.shows("kyoto tower")
        self.app.tap_on("kyoto tower")
        self.app.until(lambda: self.net.asked("/find"), "the search")
        self.assertEqual(self.net.asked("/find")[-1].query, "q=kyoto%20tower")

    KEYBOARD = 836  # the Jolla Phone's, in portrait

    def test_on_the_keyboard(self):  # the field on it, the dials over the field, the page under as it was
        before = self.app.page("innerHeight")
        self.app.tap_on("a.test")
        self.app.do(f"keyboard {self.KEYBOARD}")
        time.sleep(1)
        self.app.shot("address")
        clear, dial = self.app.find("icon-m-input-clear"), self.app.find("Dial A")
        self.assertTrue(H - self.KEYBOARD - 150 < clear[1] < H - self.KEYBOARD, clear)
        self.assertTrue(H / 3 < dial[1] < clear[1], dial)
        self.assertEqual(self.app.page("innerHeight"), before)
        self.app.key("Backspace")
        self.app.text("kyo")
        self.app.shows("kyoto tower")
        time.sleep(0.5)
        self.app.shot("address-typed")
        self.assertLess(self.app.find("kyoto tower")[1], clear[1])
        x, y = clear[0] / 2, clear[1]
        self.app.do(f"drag {x} {y} {x} {y + 300}")  # a swipe down closes it, and the keyboard
        self.app.until(lambda: not self.app.js("Qt.inputMethod.visible"), "the keyboard goes")
        time.sleep(1)
        self.assertNotIn("kyoto tower", self.app.seen())
        self.assertGreater(self.app.find("icon-m-menu")[1], H - 160)

    def test_keyboard_leaves(self):  # one slide of the panel, whole, down; the page, its bar and the closed menu stand still
        self.app.tap_on("icon-m-menu", wait=1)
        self.app.shows("Find in page")
        self.app.tap(500, 200)
        time.sleep(0.5)
        self.app.tap_on("a.test")
        self.app.do(f"keyboard {self.KEYBOARD}")
        time.sleep(1)
        self.app.key("Backspace")
        self.app.text("kyo")
        self.app.shows("kyoto tower")
        time.sleep(0.5)
        self.app.js("""(function () {
            function child(of, name) { for (var i = 0; i < of.children.length; ++i) if (name in of.children[i]) return of.children[i];
                return null; }
            var sheet = child(browser, 'footer'), bar = child(browser, 'ink'), box = child(child(browser, 'typed'), 'seat');
            browser.objectName = 'watched';
            function told() { if (browser.objectName === 'watched' && box.shown > 0)
                console.warn('PAGE ' + JSON.stringify([box.y, box.height, browser.height, bar.y, sheet.visible])); }
            [sheet.visibleChanged, browser.heightChanged, bar.yChanged, box.yChanged, box.heightChanged].forEach(function (s) { s.connect(told); });
            told(); })()""")
        self.app.tap(500, 200)  # beside the panel: it closes, the keyboard too
        time.sleep(1.2)
        self.app.js("(function () { browser.objectName = '' })()")
        seen = []
        while not self.app.logged.empty():
            seen.append(self.app.logged.get())
        self.assertGreater(len(seen), 5)
        self.assertEqual({tuple(s[1:]) for s in seen}, {(seen[0][1], H, seen[0][3], False)})
        self.assertEqual([s[0] for s in seen], sorted(s[0] for s in seen))
        self.assertGreater(seen[-1][0], H - 100)
        self.assertGreater(self.app.find("icon-m-menu")[1], H - 160)

    def test_new_tab_on_the_keyboard(self):
        self.app.js("newTab()")
        self.app.shows("Dial A")
        self.app.do(f"keyboard {self.KEYBOARD}")
        time.sleep(1)
        self.app.shot("newtab")
        self.app.text("kyo")
        self.app.shows("kyoto tower")
        self.assertTrue(H - self.KEYBOARD - 150 < self.app.find("icon-m-input-clear")[1] < H - self.KEYBOARD)
        self.assertLess(self.app.find("kyoto tower")[1], self.app.find("icon-m-input-clear")[1])
        self.app.js("pageStack.pop(undefined, 1)")

    def test_a_pages_field(self):  # a site's own field at its foot: over the keyboard, the bar under it
        self.app.page("(document.body.innerHTML = '<div style=height:90vh></div><input id=low>', 1)")
        self.app.touch("low")
        self.app.do(f"keyboard {self.KEYBOARD}")
        time.sleep(1)
        self.app.shot("page-field")
        self.assertGreater(self.app.find("icon-m-menu")[1], H - self.KEYBOARD)
        bottom, inner, width = self.app.page("[low.getBoundingClientRect().bottom, innerHeight, innerWidth]")
        self.assertLess(inner * W / width, H - self.KEYBOARD + 5)
        self.assertLessEqual(bottom, inner + 1)

    def test_keyboards_colour(self):  # the site's, for its own fields and the address; the setting off: the ambience's
        def told():
            return self.app.do("ime")["palette"].get("highlightColor")
        self.app.js("tabs.setProperty(current, 'color', '#c02080')")
        self.app.until(lambda: self.app.js("_t") == 1, "the colour")
        self.app.page("(document.body.innerHTML = '<input id=low>', 1)")
        self.app.touch("low")
        self.app.until(lambda: told() == self.app.js("_target.toString()"), "the page's field")
        self.app.js("tabs.setProperty(current, 'color', '#20a040')")  # while the keyboard is up
        self.app.until(lambda: told() == self.app.js("_target.toString()"), "the new colour")
        self.app.set("tint", False)
        try:
            self.app.until(lambda: told() is None, "the ambience's")
            self.app.set("tint", True)
            self.field()
            self.app.until(lambda: told() == self.app.js("tint.toString()"), "the address")
        finally:
            self.app.set("tint", True)

    def test_history_suggested(self):
        self.app.go(A + "dial")
        self.app.go(A + "one")
        self.field()
        self.app.text("the di")
        self.app.shows("The dial")
        self.app.tap_on("The dial")
        self.app.loaded(A + "dial")

    def test_no_script(self):  # an address that would run in the page shown
        self.enter("javascript:document.title='stolen'")
        time.sleep(1)
        self.assertEqual(self.app.js("browser.web.title"), "One")

    def test_long_site(self):  # its end in view; no room for the rest, which stays off the menu's button
        site = "http://a-very-long-name-of-a-site-of-many-chapters.test/"
        self.net.page(site.split("/")[2] + "/chapter", "<title>Long</title>")
        self.app.go(site + "chapter")
        time.sleep(0.5)
        self.app.shot("long-site")
        self.assertNotIn("/chapter", self.app.seen())
        self.app.go(A + "one")  # a short one: the rest shows
        self.app.shows("/one")

    def test_copied(self):  # a long press on the bar's address
        x, y = self.app.find("a.test")
        self.app.do(f"hold {x} {y}")
        self.assertEqual(self.app.js("Clipboard.text"), A + "one")

    def test_new_tab_page(self):  # the Speed Dial's tile opens in a tab of its own
        self.app.js("newTab()")
        self.app.shows("Dial A")
        time.sleep(1)
        self.app.tap_on("Dial A")
        self.app.loaded(A + "dial")
        self.assertEqual(self.app.js("tabs.count"), 2)

    def test_sites_engine(self):  # "Add search engine": from the page's own description
        self.app.go(A + "engine")
        self.app.until(lambda: self.app.js("browser.web.searchLinks.length") == 1, "the page's engine")
        self.app.tap_on("icon-m-menu", wait=1)
        self.app.tap_on("Add search engine Mock")
        self.app.until(lambda: self.app.js("store.engines.some(function (e) { return e.name === 'Mock' && e.url === 'http://a.test/one?q=%s' })"),
                       "the engine kept")
        self.app.js("store.removeEngine('Mock')")


class Find(Case):
    page = A + "words"

    @classmethod
    def prepare(cls):
        cls.net.page("/words", "<title>Words</title>" + "".join(f"<p style='margin:300px 0'>needle {i}</p>" for i in range(5)) + "<p>hay")

    def setUp(self):
        self.app.go(A + "words")

    def look_for(self, words):
        self.app.tap_on("icon-m-menu", wait=1)
        self.app.tap_on("Find in page", wait=1)
        self.app.text(words)

    def count(self, is_):
        self.app.until(lambda: self.app.js("browser.findCount") == is_, f"count {is_}")

    def tearDown(self):
        self.app.js("browser.finding = false")
        time.sleep(0.4)
        super().tearDown()

    def test_next_and_previous(self):
        self.look_for("needle")
        self.count("1/5")
        self.assertIn("1/5", self.app.seen())
        self.app.tap_on("icon-m-down")
        self.count("2/5")
        self.app.tap_on("icon-m-down")
        self.count("3/5")
        self.app.until(lambda: self.app.page("scrollY") > 300, "the page follows")
        self.app.tap_on("icon-m-up")
        self.count("2/5")

    def test_turns_round(self):
        self.look_for("needle")
        self.count("1/5")
        self.app.tap_on("icon-m-up")
        self.count("5/5")

    def test_none(self):
        self.look_for("nothing like it")
        self.count("0")

    def test_close(self):
        self.look_for("needle")
        self.count("1/5")
        icons = [i for i in self.app.do("items") if i.get("icon", "").startswith("icon-m-clear")]
        self.app.tap(*max((i["x"], i["y"]) for i in icons))  # the strip's end; the other empties the field
        self.assertEqual(self.app.js("[browser.finding, browser.findCount]"), [False, ""])


class Zoom(Case):
    page = A + "wide"

    @classmethod
    def prepare(cls):
        cls.net.page("/wide", "<title>Wide</title><p style='height:4000px'>wide")

    def setUp(self):
        self.app.set("zoom", 100)
        self.app.go(A + "wide")

    def width(self, is_):  # what a page measures: 412 at 100 %, as an Android phone
        self.app.until(lambda: abs(self.app.page("innerWidth") - is_) <= 1, f"{is_} px wide")

    def test_default(self):
        self.width(412)
        self.app.set("zoom", 150)
        self.width(275)
        self.app.go(B + "wide")
        self.width(275)

    def test_largest(self):  # what the settings and the menu offer is what the page does
        self.app.set("zoom", 200)
        self.width(206)

    def test_one_site(self):  # the menu's + and -: this site alone, kept
        self.app.tap_on("icon-m-menu", wait=1)
        self.assertIn("100 %", self.app.seen())
        self.app.tap_on("icon-m-add")
        self.app.shows("110 %")
        self.app.tap(500, 200)
        self.width(round(412 / 1.1))
        self.app.go(B + "wide")
        self.width(412)
        self.app.go(A + "wide")
        self.width(round(412 / 1.1))
        self.app.tap_on("icon-m-menu", wait=1)
        x = max(i["x"] for i in self.app.do("items") if i.get("icon", "").startswith("icon-m-remove"))
        self.app.tap(x, self.app.find("Zoom")[1])
        self.app.shows("100 %")
        self.app.tap(500, 200)
        self.width(412)

    def test_two_fingers(self):
        self.app.do("pinch 500 1000 200 700")
        self.app.until(lambda: self.app.page("visualViewport.scale") > 1.5, "the page grows under two fingers")
        self.assertEqual(self.app.page("innerWidth"), 412)
        self.app.do("pinch 500 1000 700 100")
        self.app.until(lambda: self.app.page("visualViewport.scale") == 1, "and back")


class Scroll(Case):
    page = A + "long"

    @classmethod
    def prepare(cls):
        cls.net.page("/long", "<title>Long</title><style>body{margin:0;height:6000px}</style><p>long")
        cls.net.page("/box", """<title>Box</title><style>body{margin:0;overflow:hidden}#b{height:100vh;overflow:auto}</style>
            <div id=b><div style=height:6000px>box</div></div>""")
        cls.net.page("/sticky", """<title>Turned</title><style>body{margin:0;height:3000px}</style>
            <script>window.turns = 0; addEventListener('resize', () => turns++)</script><p>turned""")

    def bar(self, shown):
        self.app.until(lambda: self.app.js("browser.barShown") is shown, f"the bar {'shows' if shown else 'hides'}")

    def test_a_finger(self):
        self.app.go(A + "long")
        self.bar(True)
        self.app.do("drag 500 1800 500 600")
        self.bar(False)
        self.assertGreater(self.app.page("scrollY"), 200)
        self.app.do("drag 500 900 500 1300")
        self.bar(True)

    def test_a_box(self):  # its own scroll, told by the page's script channel
        self.app.go(A + "box")
        self.bar(True)
        self.app.do("drag 500 1800 500 600")
        self.app.until(lambda: self.app.page("b.scrollTop") > 200, "the box scrolls")
        self.bar(False)
        self.app.do("drag 500 900 500 1300")
        self.bar(True)

    def test_a_new_page_shows_the_bar(self):
        self.app.go(A + "long")
        self.app.do("drag 500 1800 500 600")
        self.bar(False)
        self.app.go(A + "box")
        self.bar(True)

    def test_turned(self):
        self.app.go(A + "sticky")
        try:
            self.app.js("browser.allowedOrientations = 2")
            self.app.until(lambda: self.app.js("browser.isLandscape"), "the page turns")
            self.app.until(lambda: self.app.page("innerWidth > innerHeight && turns > 0"), "the site is told")
            self.assertAlmostEqual(self.app.page("innerWidth"), 412 * (H - 90) / W, delta=2)  # clear of the camera
            self.app.shot("landscape")
        finally:
            self.app.js("browser.allowedOrientations = 1")
        self.app.until(lambda: self.app.page("innerWidth") == 412, "and back")

    def test_notch(self):  # the page under the black band, clear of the camera
        self.app.go(A + "long")
        before = self.app.page("innerHeight")
        self.app.set("notch", True)
        self.app.until(lambda: self.app.page("innerHeight") < before, "a shorter page")
        self.assertEqual(self.app.do(f"pixel {W // 2} 60"), "#000000")
        self.app.set("notch", False)
        self.app.until(lambda: self.app.page("innerHeight") == before, "the whole screen again")


class Drawing(Case):
    """What the engine draws with: canvas, WebGL, fonts, pictures of each kind."""
    page = A + "draw"

    @classmethod
    def prepare(cls):
        cls.net.page("/draw", """<title>Draw</title><style>@font-face{font-family:Mock;src:url(/mock.ttf)}</style>
            <canvas id=c width=50 height=50></canvas>
            <span id=t style="font:40px Mock,monospace">AAAA</span><p id=e style="font-size:40px">🦅</p>""")

    def setUp(self):
        self.app.go(A + "draw")

    def test_canvas(self):
        self.assertEqual(self.app.page("(x => (x.fillStyle = '#c06a10', x.fillRect(0, 0, 50, 50), [...x.getImageData(9, 9, 1, 1).data]))"
                                       "(c.getContext('2d'))"), [192, 106, 16, 255])

    def test_web_font(self):
        self.app.says("document.fonts.check('40px Mock') && [...document.fonts][0].status", "loaded")
        self.assertNotEqual(self.app.page("t.offsetWidth"), self.app.page("(t.style.fontFamily = 'monospace', t.offsetWidth)"))

    def test_emoji(self):  # in colour
        self.assertTrue(self.app.page("(() => { var k = document.createElement('canvas'), x = k.getContext('2d'); x.font = '40px sans-serif';"
                                      " x.fillText('🦅🌸', 0, 40); var d = x.getImageData(0, 0, 100, 60).data;"
                                      " for (var i = 0; i < d.length; i += 4) if (d[i + 3] > 200 && Math.abs(d[i] - d[i + 2]) > 30) return true;"
                                      " return false })()"))

    def test_picture_kinds(self):
        self.app.page("window.sizes = {}, ['png', 'jpg', 'webp', 'avif', 'gif', 'svg'].forEach(k => { var i = new Image();"
                      " i.onload = () => sizes[k] = i.naturalWidth; i.onerror = () => sizes[k] = 0; i.src = '/red.' + k }), 1")
        self.app.says("Object.keys(sizes).length", 6)
        self.assertEqual(self.app.page("sizes"), dict.fromkeys(("png", "jpg", "webp", "avif", "gif", "svg"), 64))

    def test_a_page_with_no_colours_is_readable(self):  # its words are black, whatever the scheme
        self.net.page("/bare", "<title>Bare</title><p>Words")
        self.app.set("scheme", "dark")
        self.app.go(A + "bare")
        time.sleep(1)
        ink = self.app.page("getComputedStyle(document.querySelector('p')).color")
        under = self.app.do(f"pixel {W // 2} {H // 2}")
        self.assertNotEqual((ink, under), ("rgb(0, 0, 0)", "#000000"), "black words on black")

    def test_drawn_on_the_screen(self):  # what the window shows is what the page paints
        self.net.page("/colour", "<title>Colour</title><style>html{background:#c06a10}</style>")
        self.app.go(A + "colour")
        self.app.until(lambda: self.app.do(f"pixel {W // 2} {H // 2}") == "#c06a10", "its colour on the screen")


class WebGl(Case):
    """Apart: GL is in software on a test PC, and Chromium gives such a one no WebGL unless told to."""
    page = A + "gl"
    options = {"flags": "--ignore-gpu-blocklist"}

    @classmethod
    def prepare(cls):
        cls.net.page("/gl", "<title>GL</title><canvas id=g width=50 height=50></canvas>")

    def test_webgl(self):
        self.assertEqual(self.app.page("(x => { if (!x) return 'none'; x.clearColor(1, 0, 0, 1); x.clear(x.COLOR_BUFFER_BIT);"
                                       " var p = new Uint8Array(4); x.readPixels(1, 1, 1, 1, x.RGBA, x.UNSIGNED_BYTE, p); return [...p] })"
                                       "(g.getContext('webgl2'))"), [255, 0, 0, 255])


class Reader(Case):
    page = A + "story"

    @classmethod
    def prepare(cls):
        words = "The whirlwind lifts the great bird, and the sea below it stirs from shore to shore. " * 6
        story = ("<title>The great bird</title><style>body{background:rgb(9,9,200)} p{color:rgb(250,1,1)!important}</style>"
                 "<nav><a href=/other>Menu of the site</a></nav><article><h1>The great bird</h1>"
                 f"<p id=first>{words}<a id=out href=/other>onward</a> <a href='#note'>1</a></p>"
                 f"<p>{words}<a href='javascript:window.bad=1'>trap</a></p><img src=/none.png onerror='window.bad=2'>"
                 f"<p onclick='window.bad=3'>{words}</p><div style='height:3000px'></div><p id=note>{words}</p></article>"
                 "<footer>Foot of the site</footer>")
        cls.net.page("/story", story)
        # The strictest site: no inline style, no script, no HTML from a string.
        cls.net.page("/strict", story, Content_Security_Policy="default-src 'none'; require-trusted-types-for 'script'")
        cls.net.page("/other", "<title>Other</title><p>Two words")

    def setUp(self):
        self.app.alone()
        self.app.go(A + "story")

    def inside(self, expression):
        return self.app.page(f"(function (root) {{ return {expression} }})(window.fuyoReader && fuyoReader.root)", world="App")

    def choose(self):
        self.app.tap_on("icon-m-menu")
        self.app.answer("Reader mode")

    def read(self):
        self.choose()
        self.app.until(lambda: self.app.js("browser.web.reading"), "the article alone")

    def test_article_alone(self):
        self.read()
        self.app.shot("reader")
        text = self.inside("root.textContent")
        self.assertIn("The whirlwind lifts the great bird", text)
        self.assertIn("a.test", text)
        self.assertNotIn("Menu of the site", text)
        self.assertNotIn("Foot of the site", text)
        self.assertEqual(self.app.page("getComputedStyle(document.body).display"), "none")

    def test_the_phones_colours(self):
        for scheme, dark in (("dark", True), ("light", False)):
            self.app.set("scheme", scheme)
            self.app.go(A + "story")
            self.read()
            ground = self.app.page("getComputedStyle(document.documentElement).backgroundColor")
            words = self.inside("getComputedStyle(root.querySelector('p')).color")
            level = [int(float(c)) for c in ground[4:-1].split(",")]
            self.assertEqual(max(level) < 60, dark, ground)
            self.assertNotEqual(words, "rgb(250, 1, 1)")
            self.assertIn(self.app.js("Theme.fontFamily"), self.inside("getComputedStyle(root.querySelector('p')).fontFamily"))
        self.app.set("scheme", "ambience")

    def test_nothing_runs(self):  # no handler, no javascript: link, no style of the site
        self.read()
        self.assertEqual(self.inside("Array.from(root.querySelectorAll('*')).filter(e => e.getAttributeNames().some(n => /^on|^style$/.test(n))"
                                     " && e.localName !== 'main').length"), 0)
        self.assertEqual(self.inside("Array.from(root.querySelectorAll('a')).filter(a => /^javascript:/i.test(a.href)).length"), 0)
        self.assertEqual(self.inside("root.querySelectorAll('script, style, iframe, form, input').length"), 0)
        self.assertIsNone(self.app.page("document.querySelector('fuyo-reader').shadowRoot"))

    def test_back_to_the_page(self):  # where it was
        self.app.page("scrollTo(0, 900)")
        self.read()
        self.assertEqual(self.app.page("scrollY"), 0)
        self.choose()
        self.app.until(lambda: not self.app.js("browser.web.reading"), "the page again")
        self.app.says("[Math.round(scrollY), getComputedStyle(document.body).display, getComputedStyle(document.documentElement).height !== 'auto',"
                      " document.querySelector('fuyo-reader')]", [900, "block", True, None])

    def test_strict_site(self):
        self.app.go(A + "strict")
        self.read()
        self.assertIn("The whirlwind lifts the great bird", self.inside("root.textContent"))
        self.assertEqual(self.inside("getComputedStyle(root.querySelector('main')).maxWidth !== 'none'"), True)

    def test_footnote(self):  # its place in the article
        self.read()
        self.inside("root.querySelector('a[href$=\"#note\"]').click()")
        self.app.until(lambda: self.app.page("scrollY") > 300, "down to the note")
        self.assertTrue(self.app.js("browser.web.reading"))

    def test_link(self):  # the next page is a page like another
        self.read()
        self.inside("root.querySelector('a[href$=\"/other\"]').click()")
        self.app.loaded(A + "other")
        self.assertFalse(self.app.js("browser.web.reading"))

    def test_page_moves_on(self):  # the site's script shows something else at a new address
        self.read()
        self.app.page("history.pushState(1, '', '/story2'), 1")
        self.app.until(lambda: not self.app.js("browser.web.reading"), "the page again")
        self.app.says("getComputedStyle(document.body).display", "block")

    def test_no_article(self):
        self.app.go(A + "other")
        self.choose()
        self.app.shows("No article found on this page")
        self.assertFalse(self.app.js("browser.web.reading"))


class Passwords(Case):
    page = A + "login"

    @classmethod
    def prepare(cls):
        cls.net.page("/login", "<title>Login</title><form action=/in method=post><input id=n name=n><input id=p name=p type=password>"
                               "<button id=go>go</button></form>")
        cls.net.page("/in", "<title>In</title>")

    def log_in(self):
        self.app.go(A + "login")
        for field, words in (("n", "me"), ("p", "secret")):
            self.app.touch(field)
            self.app.text(words)
            self.app.says(f"{field}.value", words)
        self.app.touch("go")
        self.app.until(lambda: self.app.js("browser.web.title") == "In", "logged in")

    def test_none_offered(self):  # they would be kept unencrypted: only for who asks for it
        self.log_in()
        time.sleep(1.5)
        self.assertNotIn("Save", self.app.seen())

    def test_offered_when_asked_for(self):  # and still filled in once the offer is off again
        self.app.set("passwords", True)
        self.log_in()
        self.app.answer("Save", "Save the password for me on http://a.test?")
        self.app.set("passwords", False)
        self.app.go(A + "login")
        self.app.says("p.value", "secret")
        self.app.js("store.removeAllPasswords()")

    def test_keyboard_named(self):  # the page tells of the KeePass keyboard
        self.app.push("PasswordsPage")
        self.app.shows("KeePass Keyboard")
        self.app.shot("passwords")
        self.app.js("pageStack.pop(browser, 1)")
