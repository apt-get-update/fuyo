"""What a site may ask of the phone: dialogs, permissions, notifications, its certificate, the
camera, sound and video, the full screen, another app."""
import time

from harness import A, B, Case, SA

BIG = "<style>body{margin:16px;font:20px sans-serif}button,video{display:block;font-size:26px;margin:14px 0;width:90%}</style>"


class Dialogs(Case):
    page = A + "talk"

    @classmethod
    def prepare(cls):
        cls.net.page("/talk", f"<title>Talk</title>{BIG}<button id=b>go</button><p>words")
        cls.net.page("/next", "<title>Next</title>")

    def setUp(self):
        self.app.alone()
        self.app.go(A + "talk")

    def on_touch(self, script):
        self.app.page(f"b.onclick = () => {{ {script} }}, 1")
        self.app.touch("b")

    def test_alert(self):
        self.on_touch("alert('Mind the gap'); window.after = 1")
        self.app.answer("OK", "a.test\nMind the gap")
        self.app.says("window.after", 1)

    def test_confirm(self):
        for row, said in (("OK", True), ("Cancel", False)):
            self.on_touch("window.said = confirm('Sure?')")
            self.app.answer(row, "Sure?")
            self.app.says("window.said", said)

    def test_prompt(self):  # Fuyo has no such question: the answer is none, and the page goes on
        self.on_touch("window.said = [prompt('Name?', 'me')]")
        self.app.says("window.said", [None])

    def test_leave_page(self):  # beforeunload: stay, then go
        self.app.page("addEventListener('beforeunload', e => { e.preventDefault(); e.returnValue = 'x' }), 1")
        self.app.touch("b")  # a page never touched has no say
        for row, title in (("Cancel", "Talk"), ("OK", "Next")):
            self.app.js(f"browser.web.url = '{A}next'")
            self.app.answer(row, "a.test")
            self.app.until(lambda title=title: self.app.js("[browser.web.title, browser.web.loading]") == [title, False], title)

    def test_leave_page_untouched(self):
        self.app.page("addEventListener('beforeunload', e => { e.preventDefault(); e.returnValue = 'x' }), 1")
        self.app.go(A + "next")

    def test_password_wanted(self):  # a site behind HTTP authentication: the engine's own question
        self.net.page("/private", "<title>Keep out</title>", status=401, WWW_Authenticate='Basic realm="Mock"')
        self.app.js(f"browser.web.url = '{A}private'")
        self.app.shows('Enter username and password for "Mock" at http://a.test')
        self.app.tap_on("Cancel")
        self.app.until(lambda: self.app.js("browser.web.title") == "Keep out", "the site's refusal")


class Permissions(Case):
    page = SA + "ask"
    options = {"flags": "--use-fake-device-for-media-stream"}
    ASKS = {
        "geo": "navigator.geolocation.getCurrentPosition(() => said('position'), e => said('error ' + e.code), {timeout: 3000})",
        "note": "Notification.requestPermission().then(said)",
        "cam": "navigator.mediaDevices.getUserMedia({video: true}).then(s => { window.s = s; said(s.getVideoTracks()[0].readyState) }, e => said(e.name))",
        "mic": "navigator.mediaDevices.getUserMedia({audio: true}).then(s => { window.s = s; said(s.getAudioTracks()[0].readyState) }, e => said(e.name))",
        "both": "navigator.mediaDevices.getUserMedia({audio: true, video: true}).then(s => { window.s = s; said(s.getTracks().length) }, e => said(e.name))",
        "clip": "navigator.clipboard.readText().then(t => said('read ' + t), e => said(e.name))",
        "write": "navigator.clipboard.writeText('from the page').then(() => said('written'), e => said(e.name))",
    }

    @classmethod
    def prepare(cls):
        cls.net.page("/ask", f"<title>Ask</title>{BIG}<script>window.log = []; function said(x) {{ log.push(x) }}</script>" + "".join(
            f'<button id={k} onclick="{v}">{k}</button>' for k, v in cls.ASKS.items()) + "<video id=v autoplay muted width=200></video>")

    def setUp(self):
        self.app.go(SA + "ask")

    def ask(self, what, question, row):
        self.app.touch(what)
        self.app.answer(row, f"a.test asks: {question}")

    def test_camera_and_microphone(self):
        self.app.touch("both")
        self.app.answer("Allow")
        self.app.says("log", [2])

    def test_location_allowed(self):  # no position on this PC (code 2), but not refused (code 1)
        self.app.touch("geo")
        self.app.answer("Allow")
        self.app.until(lambda: self.app.page("log[0]") in ("error 2", "error 3", "position"), "an answer that is no refusal")

    def test_clipboard_read(self):
        self.app.js("Clipboard.text = 'a secret'")
        self.app.touch("clip")
        self.app.answer("Allow", "a.test asks: Clipboard")
        self.app.says("log", ["read a secret"])

    def test_clipboard_write(self):
        self.app.js("Clipboard.text = ''")
        self.app.touch("write", wait=1)
        if "Allow" in self.app.seen():
            self.app.answer("Allow")
        self.app.says("log", ["written"])
        self.assertEqual(self.app.js("Clipboard.text"), "from the page")

    def test_not_from_http(self):  # no camera at all for a page not encrypted
        self.app.go(A + "ask")
        self.assertIs(self.app.page("navigator.mediaDevices === undefined"), True)


class Notifications(Case):
    page = SA + "note"

    @classmethod
    def prepare(cls):
        cls.net.page("/note", f"""<title>Note</title>{BIG}<button id=b onclick="Notification.requestPermission().then(p => log.push(p))">ask</button>
            <script>window.log = []; function send(t) {{ window.n = new Notification(t, {{ body: 'from the page' }});
              for (const e of ['show', 'click', 'close', 'error']) n['on' + e] = () => log.push(e) }}</script>""")

    def test_notification(self):
        self.app.touch("b")
        self.app.answer("Always allow", "a.test asks: Notifications")
        self.app.says("log", ["granted"])
        self.app.page("log.length = 0, send('Hello'), 1")
        note = self.app.until(lambda: [b for b in self.app.bus if b["method"] == "Notify"], "a Sailfish notification")[-1]
        self.assertEqual((note["args"][3], note["args"][4]), ("Hello", "a.test\nfrom the page"))
        self.app.says("log", ["show"])
        self.app.tell(f"signal {note['id']} default")
        self.app.says("log.includes('click')")
        self.app.page("log.length = 0, send('Again'), 1")
        note = self.app.until(lambda: [b for b in self.app.bus if b["method"] == "Notify" and b["args"][3] == "Again"], "another")[-1]
        self.app.says("log", ["show"])
        self.app.tell(f"closed {note['id']}")
        self.app.says("log", ["show", "close"])


class Certificate(Case):
    page = A + "start"

    @classmethod
    def prepare(cls):
        cls.net.page("/start", "<title>Start</title>")
        cls.net.page("/safe", "<title>Let through</title>")
        cls.net.page("/mixed", "<title>Mixed</title><script src=https://bad.test/x.js></script><img id=i src=https://bad.test/red.png>")

    def setUp(self):
        self.net.bad = "bad"
        self.app.go(A + "start")

    def visit(self):
        self.app.js("browser.web.url = 'https://bad.test/safe'")

    def title(self, is_):
        self.app.until(lambda: self.app.js("[browser.web.title, browser.web.loading]") == [is_, False], is_)

    def test_1_refused(self):  # named for their order: what is allowed below stays so
        self.visit()
        self.app.shows("Go back")
        self.assertTrue([t for t in self.app.seen() if t.startswith("bad.test is not safe: ")], self.app.seen())
        self.app.answer("Go back")
        time.sleep(1)
        self.assertEqual(self.net.asked("/safe"), [])
        self.assertNotEqual(self.app.js("browser.web.title"), "Let through")

    def test_2_a_piece_of_a_page(self):  # refused without a question
        self.app.go(A + "mixed")
        time.sleep(1)
        self.assertFalse(self.app.js("!!browser._asking"))
        self.assertEqual(self.app.page("i.naturalWidth"), 0)

    def test_3_always(self):  # this certificate, on this site; kept over a restart
        self.visit()
        self.app.answer("Always go on to bad.test")
        self.title("Let through")
        self.app.restart(A + "start")
        self.visit()
        self.title("Let through")

    def test_4_forgotten(self):  # from the padlock
        self.visit()
        self.title("Let through")
        self.app.tap_on("icon-s-outline-secure", wait=1)
        self.assertIn("bad.test\nEncrypted, a certificate error always allowed", self.app.seen())
        self.app.tap_on("Forget the certificate exception")
        self.assertFalse(self.app.js("store.sslAllowed('https://bad.test/')"))

    def test_5_another_certificate(self):  # the exception was for the first one only
        self.app.restart(A + "start")  # the engine remembers a yes as long as it runs
        self.visit()
        self.app.answer("Always go on to bad.test")
        self.title("Let through")
        self.app.stop()
        self.net.bad = "bad2"
        self.app.start(A + "start")
        self.visit()
        self.app.answer("Go back", "bad.test is not safe")


class Media(Case):
    """When a page may play; a silent file, and no sound device in the test's machine."""
    page = A + "play"

    @classmethod
    def prepare(cls):
        cls.net.page("/play", f"""<title>Play</title>{BIG}<video id=v width=300></video><button id=b>go</button>
            <script>window.log = []; b.onclick = () => v.play().then(() => log.push('plays'), e => log.push(e.name))</script>""")

    def setUp(self):
        self.app.go(A + "play")

    def test_not_without_a_touch(self):
        self.app.page("v.src = '/media/h264-aac.mp4', v.play().then(() => log.push('plays'), e => log.push(e.name)), 1")
        self.app.says("log", ["NotAllowedError"])

    def test_without_a_touch_when_allowed(self):  # the site's setting
        self.app.js(f"store.setSiteOption('{A}', 'wa_playback_needs_gesture', 2)")
        self.app.until(lambda: not self.app.js("browser.web.settings.playbackRequiresUserGesture"), "the setting")
        try:
            self.app.go(A + "play")
            self.app.page("v.src = '/media/h264-aac.mp4', v.play().then(() => log.push('plays'), e => log.push(e.name)), 1")
            self.app.says("log", ["plays"])
        finally:
            self.app.js(f"store.setSiteOption('{A}', 'wa_playback_needs_gesture', 0)")


class FullScreen(Case):
    page = A + "film"

    @classmethod
    def prepare(cls):
        cls.net.page("/film", f"""<title>Film</title>{BIG}<video id=v src=/media/vp9-opus.webm loop muted></video>
            <button id=b onclick="v.requestFullscreen()">full</button>
            <div id=d style="background:#123456"><button id=out onclick="document.exitFullscreen()">out</button></div>
            <button id=b2 onclick="d.requestFullscreen()">element</button>""")

    def setUp(self):
        self.app.alone()
        self.app.go(A + "film")

    def full(self, is_):
        self.app.until(lambda: self.app.js("browser.fullScreen") is is_, f"full screen: {is_}")

    def test_video(self):
        self.app.touch("b", wait=0.2)
        self.full(True)
        self.app.shows("a.test is in full screen")
        self.app.until(lambda: self.app.page("v.getBoundingClientRect().height >= innerHeight"), "the whole page")
        self.app.until(lambda: "icon-m-menu" not in [i.split("?")[0] for i in self.app.seen("icon")], "the bar goes")
        self.app.page("document.exitFullscreen(), 1")
        self.full(False)
        self.app.until(lambda: "icon-m-menu" in [i.split("?")[0] for i in self.app.seen("icon")], "the bar comes back")

    def test_screen_stays_on(self):  # while the video plays, no longer
        self.app.js("browser.web.watched")
        self.app.touch("b")
        self.full(True)
        self.app.page("v.pause(), 1")
        self.app.until(lambda: not self.app.js("browser.web.watched"), "paused: the screen may go off")
        self.app.page("v.play(), 1")
        self.app.until(lambda: self.app.js("browser.web.watched"), "it plays: the screen stays on")
        self.app.page("document.exitFullscreen(), v.pause(), 1")
        self.app.until(lambda: not self.app.js("browser.web.watched"), "the end: the screen may go off")

    def test_element_and_its_own_button(self):
        self.app.touch("b2")
        self.full(True)
        self.app.touch("out")
        self.full(False)

    def test_another_tab(self):  # a tab left in full screen does not keep the bar away
        self.app.touch("b")
        self.full(True)
        self.app.open(B + "film")
        self.full(False)

    def test_a_page_left(self):
        self.app.touch("b")
        self.full(True)
        self.app.js(f"browser.web.url = '{B}film'")
        self.app.loaded(B + "film")
        self.full(False)


class OtherApps(Case):
    """Fuyo's own ways out: the share window, a link for another app (Questions has its refusal)."""
    page = A + "out"

    @classmethod
    def prepare(cls):
        cls.net.page("/out", "<title>Out</title>")

    def test_share_page(self):
        self.app.tap_on("icon-m-menu", wait=1)
        self.app.tap_on("icon-m-share")
        self.app.until(lambda: self.app.called("share"), "Sailfish's share window")
        self.assertIn(A + "out", str(self.app.called("share")[-1]))
        self.assertIn("text/x-url", str(self.app.called("share")[-1]))
