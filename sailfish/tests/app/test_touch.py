"""The finger on a page: text chosen, fields and the keyboard, lists, long presses, uploads."""
import time

from harness import A, Case, W

STYLE = "<style>body{margin:16px;font:20px sans-serif}input,textarea,select,button{display:block;font-size:20px;width:90%;margin:14px 0}</style>"


class Fields(Case):
    """Words from Sailfish's keyboard into a page, and what the keyboard is told."""
    page = A + "form"

    @classmethod
    def prepare(cls):
        cls.net.page("/form", f"""<title>Form</title>{STYLE}<form action=/sent>
            <input id=n name=n><input id=p name=p type=password><input id=u type=number><textarea id=t rows=3></textarea>
            <input id=d type=date value=2026-01-02><input id=k type=checkbox style=width:40px;height:40px>
            <div id=rich contenteditable style="min-height:40px;border:1px solid">words</div><button>send</button></form><p id=away style=margin-top:200px>away
            <script>window.log = []; for (const e of ['compositionstart', 'compositionend', 'input', 'change'])
              n.addEventListener(e, x => log.push(e + ':' + n.value))</script>""")
        cls.net.page("/sent", "<title>Sent</title>")

    def setUp(self):
        self.app.go(A + "form")

    def test_words(self):
        self.app.touch("n")
        self.app.until(lambda: self.app.page("document.activeElement.id") == "n", "the field")
        self.app.text("Kyōto 東京")
        self.app.says("n.value", "Kyōto 東京")
        self.app.key("Backspace")
        self.app.says("n.value", "Kyōto 東")

    def test_preedit(self):  # a word under way (the keyboard's prediction, Japanese), then chosen
        self.app.touch("n")
        self.app.do("preedit とう")
        self.app.says("n.value", "とう")
        self.app.text("東京")
        self.app.says("n.value", "東京")
        log = self.app.page("log")
        self.assertEqual((log[0].split(":")[0], sum(x.startswith("compositionend") for x in log)), ("compositionstart", 1), log)

    def test_enter_sends(self):
        self.app.touch("n")
        self.app.text("x")
        self.app.says("n.value", "x")
        self.app.key("Return")
        self.app.until(lambda: self.app.js("browser.web.title") == "Sent", "the form goes")
        self.assertEqual(self.net.asked("/sent")[-1].query.split("&")[0], "n=x")

    def test_lines(self):
        self.app.touch("t")
        self.app.text("one")
        self.app.key("Return")
        self.app.text("two")
        self.app.says("t.value", "one\ntwo")

    def test_rich_text(self):
        self.app.touch("rich")
        self.app.text("er")
        self.app.until(lambda: "er" in self.app.page("rich.textContent"), "typed in it")

    def test_keyboard_asked(self):  # it comes for a field, and goes with it
        self.app.touch("n")
        self.app.until(lambda: self.app.do("ime")["enabled"], "the engine takes the keyboard's words")
        self.app.touch("away")
        self.app.until(lambda: not self.app.do("ime")["enabled"], "no more")

    def test_keyboard_kinds(self):  # digits for a number, hidden words for a password
        self.app.touch("u")
        self.app.until(lambda: self.app.do("ime")["digits"], "digits")
        self.app.touch("p")
        self.app.until(lambda: self.app.do("ime")["hidden"], "hidden")

    def test_checkbox(self):
        self.app.touch("k")
        self.app.says("k.checked", True)

    def test_date(self):  # its parts typed
        x, y, w = self.app.page("(r => [r.x + 14, r.y + r.height / 2, innerWidth])(d.getBoundingClientRect())")
        self.app.tap(x * W / w, y * W / w)
        self.app.key("3")
        self.app.says("d.value", "2026-03-02")

    def test_calendar(self):  # the engine's, in a window of its own: today's month, a day tapped
        x, y, w = self.app.page("(r => [r.right - 14, r.y + r.height / 2, innerWidth])(d.getBoundingClientRect())")
        self.app.tap(x * W / w, y * W / w)
        left, top, width, height = self.app.until(lambda: self.app.do("popups"), "the calendar")[0]
        time.sleep(0.5)
        self.app.tap(left + width / 2, top + height / 2)
        self.app.until(lambda: self.app.page("d.value") not in ("", "2026-01-02"), "a day chosen")
        self.assertTrue(self.app.page("d.value").startswith("2026-01-"))
        self.app.until(lambda: not self.app.do("popups"), "the calendar goes")


class Chosen(Case):
    """Text chosen in fields: Sailfish's bar at the top, copy, paste, all."""
    page = A + "text"

    @classmethod
    def prepare(cls):
        cls.net.page("/text", f"<title>Text</title>{STYLE}<p id=p>Some words to choose here</p><input id=n value=password><input id=m>"
                     "<input id=s type=password value=hush>")

    def setUp(self):
        self.app.go(A + "text")
        self.app.js("Clipboard.text = 'from the clipboard'")

    def test_copy_from_a_field(self):
        x, y, w = self.app.page("(r => [r.x + 40, r.y + r.height / 2, innerWidth])(n.getBoundingClientRect())")
        self.app.do(f"hold {x * W / w} {y * W / w}")
        self.app.shows("Copy")
        time.sleep(0.4)
        self.assertLess(self.app.find("Copy")[1], 400)  # at the top: the keyboard hides the foot
        self.app.tap_on("Copy")
        self.assertEqual(self.app.js("Clipboard.text"), "password")

    def test_paste(self):
        self.app.touch("m")
        self.app.hold("m")
        self.app.shows("Paste")
        time.sleep(0.4)
        self.app.tap_on("Paste")
        self.app.says("m.value", "from the clipboard")

    def test_select_all(self):
        self.app.hold("p")
        self.app.shows("Select all")
        time.sleep(0.4)
        self.app.tap_on("Select all")
        self.app.until(lambda: "Some words to choose here" in self.app.page("getSelection().toString()"), "all of it")
        self.app.shows("Copy")

    def test_never_a_password(self):
        self.app.hold("s")
        time.sleep(1)
        self.assertNotIn("Copy", self.app.seen())
        self.assertNotIn("Share", self.app.seen())

    def test_share(self):
        self.app.hold("p")
        self.app.shows("Share")
        time.sleep(0.4)
        self.app.tap_on("Share")
        self.app.until(lambda: self.app.called("share"), "Sailfish's share window")
        self.assertIn("text/plain", str(self.app.called("share")[-1]))


class LongPress(Case):
    page = A + "press"

    @classmethod
    def prepare(cls):
        cls.net.page("/press", f"""<title>Press</title>{STYLE}<a id=l href=/target>a link</a><br><img id=i src=/red.png width=120 height=120><br>
            <a id=il href=/target><img src=/red.png width=120 height=120></a><p id=t>words</p>
            <a id=f href=file:///etc/hosts>a file</a>""")
        cls.net.page("/target", "<title>Target</title>")

    def setUp(self):
        self.app.alone()
        self.app.go(A + "press")

    def tearDown(self):
        self.app.tap(500, 60)
        super().tearDown()

    def menu(self, element, row):
        self.app.hold(element)
        self.app.shows(row)
        time.sleep(0.5)
        return self.app.seen()

    def test_link(self):
        seen = self.menu("l", "Open in new tab")
        for row in (A + "target", "Copy link", "Share link"):
            self.assertIn(row, seen)
        self.assertNotIn("Save image", seen)
        self.app.tap_on("Open in new tab")
        self.app.until(lambda: self.app.js("tabs.count") == 2, "a tab more")
        self.assertEqual(self.app.js("current"), 0)  # behind
        self.app.until(lambda: self.app.js("tabs.get(1).title") == "Target", "loaded there")
        self.assertEqual(self.url(), "press")

    def test_copy_link(self):
        self.menu("l", "Copy link")
        self.app.tap_on("Copy link")
        self.assertEqual(self.app.js("Clipboard.text"), A + "target")

    def test_image(self):
        seen = self.menu("i", "Save image")
        for row in ("Open image in new tab", "Copy image address"):
            self.assertIn(row, seen)
        self.assertNotIn("Copy link", seen)
        self.app.tap_on("Copy image address")
        self.assertEqual(self.app.js("Clipboard.text"), A + "red.png")

    def test_image_in_a_tab(self):
        self.menu("i", "Open image in new tab")
        self.app.tap_on("Open image in new tab")
        self.app.until(lambda: self.app.js("tabs.count") == 2 and self.app.js("tabs.get(1).url") == A + "red.png", "the image's tab")

    def test_image_in_a_link(self):  # both
        seen = self.menu("il", "Save image")
        self.assertIn("Copy link", seen)

    def test_save_image(self):  # asks where
        folder = self.app.home / "Pictures"
        folder.mkdir(exist_ok=True)
        self.menu("i", "Save image")
        self.app.tap_on("Save image")
        self.app.until(lambda: self.app.js("pageStack.currentPage.selectedPath !== undefined && !pageStack.busy"), "the folder picker")
        self.app.js(f"(function () {{ var p = pageStack.currentPage; p.path = '{folder}'; p.accept() }})()")
        self.app.until(lambda: (folder / "red.png").exists(), "saved there")
        self.app.until(lambda: (folder / "red.png").read_bytes()[:4] == b"\x89PNG", "the image itself")
        self.app.until(lambda: self.app.js("pageStack.depth") == 1, "back on the page")

    def test_a_file_link(self):  # never opened from the web: not even offered
        self.assertNotIn("Open in new tab", self.menu("f", "Copy link"))
        self.app.tap(500, 60)
        self.app.touch("f")
        time.sleep(0.5)
        self.assertEqual(self.url(), "press")


class Select(Case):
    """<select>: the sheet for a single one, the engine's own for the others."""
    page = A + "select"

    @classmethod
    def prepare(cls):
        cls.net.page("/select", f"""<title>Select</title>{STYLE}<label for=g>Fruit</label><select id=g>
            <optgroup label=Red><option>Apple<option>Cherry</optgroup><optgroup label=Yellow><option>Banana<option disabled>Lemon</optgroup></select>
            <select id=m multiple size=4><option>one<option>two<option>three</select>
            <iframe id=same src=/inner width=90% height=90></iframe><iframe id=other src=http://b.test/inner width=90% height=90></iframe>
            <script>window.log = []; g.onchange = () => log.push(g.value); addEventListener('message', e => log.push(e.data))</script>""")
        cls.net.page("/inner", f"<title>Inner</title>{STYLE}<select id=s aria-label=Inner><option>in one<option>in two</select>"
                     "<script>s.onchange = () => parent.postMessage(s.value, '*')</script>")

    def setUp(self):
        self.app.go(A + "select")

    def test_groups(self):
        self.app.touch("g", wait=1)
        seen = self.app.seen()
        for row in ("Fruit", "Red", "Apple", "Yellow", "Banana", "Lemon"):
            self.assertIn(row, seen)
        self.app.tap_on("Red")  # a group's name chooses nothing
        self.app.tap_on("Lemon")  # nor one that is off
        self.assertEqual(self.app.page("log"), [])
        self.app.tap_on("Banana")
        self.app.says("log", ["Banana"])

    def test_several(self):  # shown in the page itself: taps in it
        self.app.tap(*self.app.middle("m.options[1]"))
        self.app.says("[...m.selectedOptions].map(o => o.text)", ["two"])

    def frame(self, name):
        self.app.says(f"!!{name}.contentWindow && document.readyState", "complete")
        time.sleep(0.5)
        self.app.touch(name, wait=1)

    def test_same_sites_frame(self):
        self.frame("same")
        self.assertIn("in two", self.app.seen())
        self.app.tap_on("in two")
        self.app.says("log", ["in two"])

    def test_other_sites_frame(self):  # no channel there: Chromium's own list, over the page
        self.frame("other")
        self.app.shot("select-other-site")
        self.assertNotIn("in two", self.app.seen())
        left, top, width, height = self.app.until(lambda: self.app.do("popups"), "Chromium's list")[0]
        time.sleep(0.5)
        self.app.tap(left + 60, top + height * 3 / 4)
        self.app.says("log", ["in two"])
        self.app.until(lambda: not self.app.do("popups"), "the list goes")


class Upload(Case):
    page = A + "up"

    @classmethod
    def prepare(cls):
        cls.net.page("/up", f"""<title>Up</title>{STYLE}<input id=one type=file><input id=many type=file multiple accept=image/*>
            <input id=folder type=file webkitdirectory><input id=col type=color value=#ff0000><form id=f method=post action=/got
            enctype=multipart/form-data><input id=sent name=doc type=file><button id=go>go</button></form>
            <script>window.log = []; for (const e of [one, many, folder]) {{ e.onchange = () => log.push([...e.files].map(f => (f.webkitRelativePath || f.name)
              + ':' + f.size)); e.oncancel = () => log.push('cancel') }} col.onchange = () => log.push(col.value)</script>""")
        cls.net.page("/got", "<title>Got it</title>")
        docs = cls.app.home / "Documents"
        (docs / "sub").mkdir(parents=True)
        (docs / "été 1.txt").write_text("12345")
        (docs / "two.png").write_bytes(b"\x89PNG")
        (docs / "sub/deep.txt").write_text("1")
        cls.docs = docs

    def setUp(self):
        self.app.go(A + "up")

    def picker(self, element):
        """What fakes/Sailfish/WebView/Pickers is asked, in place of Sailfish's file pages."""
        self.app.touch(element)
        return self.app.until(self.asked, "the picker")

    def asked(self):
        return self.app.js("(function () { for (var i = 0; i < browser.children.length; ++i) if (browser.children[i].fakePicker)"
                           " return [browser.children[i].mimeType, browser.children[i].mode]; return null })()")

    def give(self, *paths):
        self.app.js("(function () { for (var i = 0; i < browser.children.length; ++i) if (browser.children[i].fakePicker)"
                    f" return browser.children[i].give({[str(p) for p in paths]}) }})()")

    def test_one(self):
        self.assertEqual(self.picker("one"), ["", 0])
        self.give(self.docs / "été 1.txt")
        self.app.says("log", [["été 1.txt:5"]])

    def test_none(self):
        self.picker("one")
        self.give()
        self.app.says("log", ["cancel"])
        self.assertEqual(self.app.page("one.files.length"), 0)

    def test_several(self):
        self.assertEqual(self.picker("many"), ["image/*", 3])
        self.give(self.docs / "two.png", self.docs / "été 1.txt")
        self.app.says("log.length && log[0].length", 2)

    def test_folder(self):
        self.app.touch("folder")
        self.app.until(lambda: self.app.js("pageStack.currentPage.selectedPath !== undefined && !pageStack.busy"), "the folder picker")
        self.app.js(f"(function () {{ var p = pageStack.currentPage; p.path = '{self.docs}'; p.accept() }})()")
        self.app.until(lambda: self.app.page("log.length"), "the files")
        files = [f for f in self.app.page("log[0]") if "/.:" not in f]  # the engine adds the folder itself, as "."
        self.assertEqual(files, ["Documents/sub/deep.txt:1", "Documents/two.png:4", "Documents/été 1.txt:5"])

    def test_sent(self):  # its name and its bytes, as the site gets them
        self.picker("sent")
        self.give(self.docs / "été 1.txt")
        self.app.says("sent.files.length", 1)
        self.app.touch("go")
        self.app.until(lambda: self.app.js("browser.web.title") == "Got it", "sent")
        body = self.net.asked("/got")[-1].body
        self.assertIn('filename="été 1.txt"'.encode(), body)
        self.assertIn(b"\r\n\r\n12345\r\n", body)

    def test_colour(self):
        self.app.touch("col")
        self.app.until(lambda: self.app.js("pageStack.currentPage.fakeColour !== undefined && !pageStack.busy"), "the colour picker")
        self.assertEqual(self.app.js("pageStack.currentPage.initialColor"), "#ff0000")
        self.app.js("pageStack.currentPage.give('#c06a10')")
        self.app.says("log", ["#c06a10"])
