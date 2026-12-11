# AI Agent: lets an AI agent drive Falkon in its own tabs, through falkon-mcp (an MCP server,
# bin/ of this repo) and Falkon's DevTools port. falkon-mcp asks here through
# $XDG_RUNTIME_DIR/falkon-aiagent.sock, one line each way: list | open URL | show ID | close ID |
# busy ID 0/1 | quit (ID: the page's DevTools id; quit answers Falkon's pid).
# The agent's tabs live in one « AI Agent » stack (needs the Tab stacks plugin), kept even with one
# tab: gold while the agent acts (and the tab it acts in glows), dim when it is done. Errors: aiagent.log next to extensions.ini.
import functools
import os
import sys
import time
import traceback

import Falkon
import shiboken6
from PySide6 import QtCore
from PySide6.QtCore import QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QWidget

KEY = 'aiagent'   # the stack's id
GOLD = '#c69a3f'
IDLE = '#7d7056'  # the stack while the agent does nothing: gold gone dim
SOCKET = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/tmp', 'falkon-aiagent.sock')
PLUGIN = None
LOG = None


def log(text):
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(time.strftime('%d/%m/%Y %H:%M:%S ') + text + '\n')


def guard(fn):
    """Run fn; an error goes to the log and back to falkon-mcp."""
    @functools.wraps(fn)
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as e:
            log(traceback.format_exc())
            return f'error: {e}'
    return run


def alive(obj):
    return obj is not None and shiboken6.isValid(obj)


def stacks():
    """The Tab stacks plugin, or None."""
    ts = sys.modules.get('tabstack')
    return ts.PLUGIN if ts else None


def bar_helper(window):
    """The widget that draws the unpinned tabs (Falkon's TabBarHelper)."""
    bar = window.tabWidget().tabBar()
    return next((c for c in bar.findChildren(QWidget) if c.metaObject().className() == 'TabBarHelper'), None)


class Glow(QWidget):
    """Drawn over a window's tab bar: the gold glow. Mouse goes through."""

    def __init__(self, helper, window):
        super().__init__(helper)
        self.window_ = window
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)

    def paintEvent(self, _):
        if PLUGIN:
            p = QPainter(self)
            PLUGIN.paint(self.window_, self.parentWidget(), p)


class AIAgent(Falkon.PluginInterface, QtCore.QObject):
    # Falkon makes this object without calling QObject's __init__: connect lambdas only
    def init(self, state, settingsPath):
        global PLUGIN, LOG
        PLUGIN = self
        LOG = os.path.join(settingsPath, 'aiagent.log')
        self.busy = {}    # tab -> when its glow ends
        self.lit = None   # the stack's colour now: gold (busy) or dim
        self.glows = {}   # window -> Glow
        self.timer = QTimer()
        self.timer.setInterval(150)
        self.timer.timeout.connect(lambda: self.fade())
        self.server = QLocalServer()
        QLocalServer.removeServer(SOCKET)
        self.server.newConnection.connect(lambda: self.accept())
        if not self.server.listen(SOCKET):
            log('socket: ' + self.server.errorString())
        QTimer.singleShot(3000, lambda: self.light())  # a restored stack left gold: dim
        self.quit = lambda: self.unload()  # before Python stops, or Falkon crashes at exit
        QApplication.instance().aboutToQuit.connect(self.quit)

    def unload(self):
        global PLUGIN
        if PLUGIN is None:
            return
        try:
            QApplication.instance().aboutToQuit.disconnect(self.quit)
        except (RuntimeError, TypeError):
            pass
        self.timer.stop()
        self.server.close()  # removes the socket file
        for g in self.glows.values():
            if alive(g):
                shiboken6.delete(g)
        self.glows.clear()
        PLUGIN = None

    def testPlugin(self):
        return True

    def accept(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda sock=sock: self.request(sock))
            sock.disconnected.connect(sock.deleteLater)

    def request(self, sock):
        while sock.canReadLine():
            line = bytes(sock.readLine()).decode().strip()
            reply = self.answer(*line.split(' ', 1)) if line else ''
            sock.write(((reply or 'ok') + '\n').encode())
            sock.flush()
            if line == 'quit':  # after the reply: Falkon saves the session and closes
                QTimer.singleShot(100, lambda: Falkon.MainApplication.instance().quitApplication())

    def tabs(self):
        """DevTools id -> tab, for the tabs of the AI Agent stack, in every window."""
        ts = stacks()
        if ts is None:
            return {}
        return {t.webView().page().devToolsId(): t for window in list(ts.windows) if alive(window)
                for t in ts.members(window, KEY)}

    @guard
    def answer(self, cmd, arg=''):
        if cmd == 'quit':
            return str(os.getpid())  # falkon-aiagent waits for it to end
        ts = stacks()
        if ts is None:
            return 'error: AI Agent needs the Tab stacks plugin: tick it in Preferences > Extensions'
        tabs = self.tabs()
        if cmd == 'list':
            return ' '.join(tabs) or '-'
        if cmd == 'open':
            window = Falkon.MainApplication.instance().getWindow()
            if KEY not in ts.stacks:
                ts.register(KEY, 'AI Agent', GOLD if self.busy else IDLE, keep=True)
            ms = ts.members(window, KEY)
            tw = window.tabWidget()
            tab = tw.webTab(tw.addView(QUrl(arg or 'about:blank'), Falkon.Qz.NT_SelectedTab))
            ts.move_tabs(window, [tab], ts.after(window, KEY) if ms else None)
            ts.join(tab, KEY)
            ts.stacks[KEY]['open'] = True
            ts.save(KEY)
            ts.apply(window)
            return tab.webView().page().devToolsId()
        tab = tabs.get(arg.split(' ')[0])
        if tab is None:
            return 'error: not an AI Agent tab'
        window = tab.browserWindow()
        if cmd == 'show':
            window.tabWidget().setCurrentIndex(tab.tabIndex())
        elif cmd == 'close':
            window.tabWidget().closeTab(tab.tabIndex())
        elif cmd == 'busy':
            self.busy[tab] = time.monotonic() + (30 if arg.endswith(' 1') else 0.4)  # 30 s: falkon-mcp died
            self.timer.start()
            self.fade()
        else:
            return 'error: unknown command'
        return 'ok'

    def light(self):
        """The stack gold while the agent acts, dim once done (only when it changes)."""
        ts = stacks()
        color = GOLD if self.busy else IDLE
        if ts and KEY in ts.stacks and (self.lit != color or ts.stacks[KEY]['color'] != color):
            self.lit = color
            ts.set_attr(KEY, color=color)

    def fade(self):
        """Drop the glows that ended; redraw the bars that glow (or just stopped)."""
        now = time.monotonic()
        self.busy = {t: end for t, end in self.busy.items() if alive(t) and end > now}
        self.light()
        if not self.busy:
            self.timer.stop()
        lit = {t.browserWindow() for t in self.busy}
        for window in lit | set(self.glows):
            g = self.glows.get(window)
            if not alive(window):
                self.glows.pop(window, None)
                continue
            if not alive(g):
                helper = bar_helper(window)
                if helper is None:
                    continue
                g = self.glows[window] = Glow(helper, window)
            g.setGeometry(g.parentWidget().rect())
            g.setVisible(window in lit)
            g.raise_()
            g.update()

    def paint(self, window, helper, p):
        p.setRenderHint(QPainter.Antialiasing)
        off = window.tabWidget().pinnedTabsCount()
        ts = stacks()
        front = ts.stacks.get(KEY, {}).get('front') if ts else None
        gold = QColor(GOLD)
        for tab in self.busy:
            if not alive(tab) or tab.browserWindow() is not window:
                continue
            r = helper.tabRect(tab.tabIndex() - off)
            if (r.width() <= 0 or not helper.isTabVisible(tab.tabIndex() - off)) and alive(front):
                r = helper.tabRect(front.tabIndex() - off)  # folded stack: its one tab glows
            path = QPainterPath()
            path.addRoundedRect(QRectF(r).adjusted(3, 4, -3, -3), 5, 5)
            for width, alpha in ((5, 0.18), (3, 0.35), (1.4, 1.0)):
                gold.setAlphaF(alpha)
                p.setPen(QPen(gold, width))
                p.drawPath(path)


Falkon.registerPlugin(AIAgent())
