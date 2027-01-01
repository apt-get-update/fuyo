"""The real Fuyo (driver.cpp in it), a hand and an eye on it, for the tests of test_*.py. Each class of
tests has its own app, in its own namespace (ns.sh), with the mock internet of net.py. Run by run.py."""
import json
import os
import pathlib
import queue
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest

from net import Net

HERE = pathlib.Path(__file__).parent
W, H = 1032, 2272  # the Jolla Phone's screen, less its rounded corners
SLOW = float(os.environ.get("SLOW", "1"))  # a busy PC: SLOW=3 waits three times as long
A, B = "http://a.test/", "http://b.test/"  # two sites of the mock internet
SA = "https://a.test/"


class App:
    """One Fuyo with its own home; start() again keeps it (a restart)."""

    def __init__(self, factory=False, flags="", settings="", rules=""):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="fuyo-"))
        self.net = Net(pathlib.Path(os.environ["FUYO_CERTS"]))
        self.site = f"http://127.0.0.1:{self.net.port}/"
        self.flags = flags
        self.rules = rules  # more of QT_LOGGING_RULES
        self.process = self.screen = None
        self.home = self.dir / "home"
        self.data = self.home / "data/dragon/fuyo"
        self.downloads = self.home / "Downloads"
        self.data.mkdir(parents=True)
        # The engine reads the CAs added by the user here (NSS), Qt in /etc/ssl/certs (ns.sh).
        shutil.copytree(pathlib.Path(os.environ["FUYO_CERTS"]) / "nssdb", self.home / ".pki/nssdb")
        if not factory:  # no list to fetch, and a Speed Dial of the mock internet's
            (self.data / "fuyo.conf").write_text("[General]\nadblockLists=\n" + settings)
            (self.data / "startpage.json").write_text(json.dumps({"dials": [{"url": A + "dial", "title": "Dial A"}]}))

    def start(self, page="index.html"):
        (self.dir / "run").mkdir(mode=0o700, exist_ok=True)
        fifo = self.dir / "fifo"
        if not fifo.exists():
            os.mkfifo(fifo)
        read, write = os.pipe()  # the display's number, free for sure (several run at once)
        self.screen = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", f"{W}x{H}x24", "-nolisten", "tcp",
                                        "-extension", "RANDR"],  # it says 1280x1024 whatever the size
                                       pass_fds=[write], stderr=subprocess.DEVNULL)
        os.close(write)
        with os.fdopen(read) as f:
            display = ":" + f.readline().strip()
        home, env = str(self.home), dict(os.environ)
        for name in ("WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY", "http_proxy", "https_proxy", "all_proxy"):
            env.pop(name, None)
        keel = os.environ["KEEL_QML"]
        env.update(HOME=home, XDG_DATA_HOME=home + "/data", XDG_CACHE_HOME=home + "/cache", XDG_CONFIG_HOME=home + "/config",
                   XDG_RUNTIME_DIR=str(self.dir / "run"), LANG="C.UTF-8", LANGUAGE="en", DISPLAY=display,
                   FUYO_DRIVER=str(fifo), FUYO_QML=str(HERE.parent.parent / "qml"), FUYO_URL=self.address(page) if page else "",
                   FUYO_BUS="dragon.fuyo.test", QML_IMPORT_PATH=f"{HERE / 'fakes'}:{keel}", KEEL_DIRECT="1", KEEL_DCONF="0",
                   QT_PLUGIN_PATH=str(pathlib.Path(keel).parent / "plugins"),  # Keel's theme: light or dark
                   KEEL_THEME_PIXEL_RATIO="1.5", KEEL_SCREEN_CUTOUTS="[[471,0,90,90]]",
                   QT_QPA_PLATFORM="xcb", QT_FORCE_STDERR_LOGGING="1", LIBGL_ALWAYS_SOFTWARE="1",
                   PULSE_SERVER="/nonexistent", ALSA_CONFIG_PATH=str(HERE / "asound.conf"),  # never a sound on this PC
                   QT_LOGGING_RULES="qt.accessibility.atspi=false" + self.rules, QTWEBENGINE_CHROMIUM_FLAGS="--touch-events=enabled " + self.flags)
        self.log, self.bus, self.answers, self.logged = [], [], queue.Queue(), queue.Queue()
        self.process = subprocess.Popen(
            ["dbus-run-session", "--", os.environ["FUYO_MOCKS"], os.environ["FUYO_BIN"]],
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
            start_new_session=True)
        threading.Thread(target=self._read, args=(self.process.stdout,), daemon=True).start()
        self.fifo = fifo
        self.until(lambda: self.do("js !!browser"), "the app starts", 30)
        self.do(f"size {W} {H}")
        self.js("browser.allowedOrientations = 1")
        if page:
            self.loaded(page)
        time.sleep(1)

    def address(self, page):
        return page if "://" in page else self.site + page

    def _read(self, out):
        while line := out.readline():
            self.log.append(line.rstrip())
            if m := re.search(r"DRV (\[.*\])$", line):  # not always at a line's start: a library's half line before it
                self.answers.put(json.loads(m[1])[0])
            elif m := re.search(r"BUS (\{.*\})$", line):
                self.bus.append(json.loads(m[1]))
            elif "PAGE " in line:
                self.logged.put(json.loads(line.split("PAGE ", 1)[1]))

    def stop(self):
        if self.process:
            try:
                self.do("quit")
                self.process.wait(15 * SLOW)
            except (subprocess.TimeoutExpired, AssertionError, OSError):
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None
        if self.screen:
            self.screen.kill()
            self.screen.wait()
            self.screen = None

    def restart(self, page=None):
        self.stop()
        self.start(page)

    def close(self):
        self.stop()
        self.net.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    # --- the hand
    def do(self, command):
        end = time.monotonic() + 20 * SLOW
        while True:
            try:
                fd = os.open(self.fifo, os.O_WRONLY | os.O_NONBLOCK)
                break
            except OSError:  # the app does not listen yet, or no more
                if self.process.poll() is not None or time.monotonic() > end:
                    raise AssertionError(f"the app is gone (exit {self.process.poll()})\n" + "\n".join(self.log[-25:])) from None
                time.sleep(0.05)
        os.write(fd, (command + "\n").encode())
        os.close(fd)
        try:
            answer = self.answers.get(timeout=20 * SLOW)
        except queue.Empty:
            raise AssertionError(f"no answer to: {command}\n" + "\n".join(self.log[-25:])) from None
        if isinstance(answer, dict) and "error" in answer:
            raise AssertionError(answer["error"])
        return answer

    def js(self, expression):
        return self.do("js " + " ".join(expression.split()))

    def page(self, expression, world="MainWorld"):
        """The page's own answer."""
        self.js(f"browser.web.runJavaScript({json.dumps(expression)}, {0 if world == 'MainWorld' else 1},"
                " function (r) { console.warn('PAGE ' + JSON.stringify(r === undefined ? null : r)) })")
        try:
            return self.logged.get(timeout=10 * SLOW)
        except queue.Empty:
            raise AssertionError(f"the page does not answer: {expression}\n" + "\n".join(self.log[-15:])) from None

    def middle(self, element):
        """An element's middle on the screen."""
        x, y, width = self.page(f"(function () {{ var e = {element}; e.scrollIntoViewIfNeeded(); var r = e.getBoundingClientRect();"
                                " return [r.x + r.width / 2, r.y + r.height / 2, innerWidth] })()")
        top = self.js("browser.notch")
        return x * W / width, y * W / width + top

    def tap(self, x, y, wait=0.7):
        self.do(f"tap {x} {y}")
        time.sleep(wait)

    def tap_on(self, what, **kw):
        self.tap(*self.find(what), **kw)

    def touch(self, element, **kw):
        """A tap on an element of the page."""
        self.tap(*self.middle(element), **kw)

    def hold(self, element):
        x, y = self.middle(element)
        self.do(f"hold {x} {y}")

    def answer(self, row, question=None):
        """The row of a sheet, once it is there and takes a tap (a question's: after half a second)."""
        self.until(lambda: row in self.seen() and (question is None or any(question in t for t in self.seen())),
                   f"{question or 'a sheet'}, with {row}")
        time.sleep(0.8)
        self.tap_on(row)

    def text(self, words):
        """Words from the keyboard, as Sailfish's gives them (an input method's commit)."""
        self.do("text " + words)

    def key(self, name):
        self.do("key " + name)

    # --- the eye
    def seen(self, key="text"):
        return [i[key] for i in self.do("items") if key in i]

    def find(self, what):
        """The middle of a text, or of an icon (icon-m-menu)."""
        for i in self.do("items"):
            if i.get("text") == what or i.get("icon", "").split("?")[0] == what:
                return i["x"], i["y"]
        raise AssertionError(f"not on the screen: {what}")

    def until(self, condition, what, seconds=8):
        """Waits for it, and gives what it answered."""
        end = time.monotonic() + seconds * SLOW
        while time.monotonic() < end:
            if answer := condition():
                return answer
            time.sleep(0.1)
        raise AssertionError(f"never: {what}\n" + "\n".join(self.log[-15:]))

    def shows(self, text, seconds=8):
        self.until(lambda: text in self.seen(), f"{text!r} on the screen", seconds)

    def says(self, expression, value=True, seconds=8):
        """Until the page's answer is this one."""
        last = []

        def same():
            last[:] = [self.page(expression)]
            return last[0] == value
        try:
            self.until(same, expression, seconds)
        except AssertionError as e:
            raise AssertionError(f"{expression}: {last[0]!r}, not {value!r}\n{e}") from None

    def loaded(self, page):
        self.until(lambda: self.js("[!!browser.web && browser.web.url.toString(), !!browser.web && browser.web.loading]")
                   == [self.address(page), False], f"{page} loaded", 20)
        time.sleep(0.4)

    def go(self, page, load=True):
        """A page in the tab shown."""
        self.js(f"browser.web.url = {json.dumps(self.address(page))}")
        if load:
            self.loaded(page)

    def open(self, page):
        """A page in a new tab, shown."""
        self.js(f"openTab({json.dumps(self.address(page))})")
        self.loaded(page)

    def alone(self):
        """One tab left, the first."""
        self.js("(function () { toSite(); while (tabs.count > 1) closeTab(tabs.count - 1); closed = [] })()")

    def set(self, key, value):
        self.js(f"store.set({json.dumps(key)}, {json.dumps(value)})")

    def push(self, name, properties="{}"):
        """A page of Fuyo's, in portrait and in place."""
        self.js(f"pageStack.push(Qt.resolvedUrl('pages/{name}.qml'), {properties}, 1)")
        self.js("pageStack.currentPage.allowedOrientations = 1")
        self.until(lambda: self.js("pageStack.currentPage.isPortrait && !pageStack.busy"), f"{name} in place")

    def memory(self):
        """The app process's own memory, in MB (GL is in software here: the textures count)."""
        pid = subprocess.run(["pgrep", "-s", str(self.process.pid), "-x", "fuyo"], capture_output=True, text=True).stdout.split()[0]
        with open(f"/proc/{pid}/status") as f:
            return next(int(line.split()[1]) for line in f if line.startswith("RssAnon")) / 1024

    def processes(self, kind):
        """The engine's processes of a kind (renderer...): their numbers."""
        out = subprocess.run(["pgrep", "-f", f"QtWebEngineProcess.*--type={kind}"], capture_output=True, text=True).stdout
        return [int(p) for p in out.split()]

    def shot(self, name):
        if os.environ.get("SHOTS"):
            self.do(f"shot {os.path.abspath(os.environ['SHOTS'])}/{name}.png")

    # --- the phone's services (mocks.cpp)
    def called(self, method):
        return [b["args"] for b in list(self.bus) if b["method"] == method]

    def tell(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()


class Case(unittest.TestCase):
    page = "index.html"
    options = {}  # App()'s
    dies = False  # a test that ends the renderer on purpose

    @classmethod
    def setUpClass(cls):
        cls.app = App(**cls.options)
        cls.net = cls.app.net
        cls.addClassCleanup(cls.app.close)
        cls.prepare()
        cls.app.start(cls.page)

    @classmethod
    def prepare(cls):
        """The site's pages, before the app starts."""

    def tearDown(self):
        faults = [line for line in self.app.log if ".qml:" in line and any(
            w in line for w in ("Error", "Unable to assign", "Binding loop", "is not a function", "is not defined"))]
        faults += [line for line in self.app.log if not self.dies and ("renderer died" in line or ":FATAL:" in line)]
        self.app.log.clear()
        self.assertEqual(faults, [])
        self.assertEqual(self.net.outside, [], "asked for outside the mock internet")

    def url(self):
        return self.app.js("browser.web.url.toString()").rsplit("/", 1)[1]
