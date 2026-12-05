# Vim keys for Falkon (qutebrowser / Vimium style). vim.js runs in every page, in an isolated
# world the page cannot see, and handles the keys before the page does; browser actions come
# back through Falkon's web channel (window.external.extra.vim), which exists only in that
# isolated world: no web page can reach it. Keymap: KEYS at the top of vim.js. Scroll step and speed: Preferences >
# Extensions > Vim > Settings, kept in Falkon's extensions.ini.
import os
import sys

import Falkon
from PySide6 import QtCore
from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QSettings, QTimer, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFormLayout, QLabel, QSpinBox

HERE = os.path.dirname(os.path.realpath(__file__))
COLORS = os.path.expanduser('~/.local/share/startpage/colors.css')  # Noctalia's, as the start page
CONF = {'step': 80, 'hold': 1400}  # hold: px/s


def target(text):
    """What the address bar would open for this text: the URL, else Falkon's default search."""
    return Falkon.LocationBar.loadAction(text.strip()).loadRequest


def run(cmd, arg):
    win = Falkon.MainApplication.instance().getWindow()
    if not win:
        return
    tabs, view = win.tabWidget(), win.weView()
    if cmd == 'tab-next':
        tabs.nextTab()
    elif cmd == 'tab-prev':
        tabs.previousTab()
    elif cmd == 'tab-first':
        tabs.setCurrentIndex(0)
    elif cmd == 'tab-last':
        tabs.setCurrentIndex(tabs.count() - 1)
    elif cmd == 'tab-close':
        tabs.requestCloseTab()
    elif cmd in ('tab-left', 'tab-right'):
        i, pinned = tabs.currentIndex(), tabs.pinnedTabsCount()
        lo, hi = (0, pinned - 1) if i < pinned else (pinned, tabs.count() - 1)  # pinned and normal tabs stay apart
        j = i + (1 if cmd == 'tab-right' else -1)
        if lo <= j <= hi:
            tabs.moveTab(i, j)
    elif cmd == 'tab-duplicate':
        tabs.duplicateTab(tabs.currentIndex())
    elif cmd == 'tab-restore':
        tabs.restoreClosedTab()
    elif cmd == 'back':
        view.back()
    elif cmd == 'forward':
        view.forward()
    elif cmd == 'reload':
        view.reload()
    elif cmd == 'reload-hard':
        view.reloadBypassCache()
    elif cmd == 'open':
        win.action('File/OpenLocation').trigger()
    elif cmd == 'open-tab':
        win.action('File/NewTab').trigger()
    elif cmd == 'open-url-tab':
        view.openUrlInNewTab(QUrl(arg), Falkon.Qz.NT_SelectedTab)
    elif cmd == 'yank':
        QGuiApplication.clipboard().setText(arg)
    elif cmd in ('paste', 'paste-tab'):
        text = QGuiApplication.clipboard().text()
        if text.strip():
            req = target(text)
            if req.url().scheme() == 'javascript':  # a script from the clipboard would run as this site
                return
            view.load(req) if cmd == 'paste' else tabs.addView(req, Falkon.Qz.NT_SelectedTab)
    elif cmd in ('find', 'find-next', 'find-prev'):
        back = QWebEnginePage.FindFlag.FindBackward if cmd == 'find-prev' else QWebEnginePage.FindFlag(0)
        page = view.page()
        def found(r):
            try:  # the tab may be closed by now
                if arg and not r.numberOfMatches():
                    page.runJavaScript('window.__falkonVimNone && __falkonVimNone()',
                                       QWebEngineScript.ScriptWorldId.ApplicationWorld.value)
            except RuntimeError:
                pass
        page.findText(arg, back, found)
    elif cmd == 'mpv':
        QProcess.startDetached('mpv', ['--force-window=immediate', arg])
    elif cmd == 'zoom-in':
        view.zoomIn()
    elif cmd == 'zoom-out':
        view.zoomOut()
    elif cmd == 'zoom-reset':
        view.zoomReset()
    elif cmd.startswith('stack-') and 'tabstack' in sys.modules:  # Tab stacks plugin, if on
        sys.modules['tabstack'].command(cmd[6:])


class Bridge(QObject):
    """window.external.extra.vim in vim.js's world: browser actions."""

    @Slot(str, str)
    def run(self, cmd, arg):
        QTimer.singleShot(0, lambda: run(cmd, arg))  # after the channel message is done


class Vim(Falkon.PluginInterface, QtCore.QObject):
    def init(self, state, settingsPath):
        self.settings = QSettings(os.path.join(settingsPath, 'extensions.ini'), QSettings.IniFormat)
        for k, v in CONF.items():
            CONF[k] = type(v)(self.settings.value('Vim/' + k, v))
        self.bridge = Bridge()
        Falkon.ExternalJsObject.registerExtraObject('vim', self.bridge)
        self.script = None
        self.watch = QFileSystemWatcher()  # new wallpaper, new colours: new pages get them
        self.watch.fileChanged.connect(lambda _: self.inject())
        self.watch.directoryChanged.connect(lambda _: self.inject())  # the file deleted and written anew
        self.inject()
        # gone before Python stops: Qt calling into a stopped Python crashes Falkon
        self.quit = lambda: self.unload()
        QApplication.instance().aboutToQuit.connect(self.quit)

    def inject(self):
        """(Re)insert vim.js with the settings in it; open pages get it on their next load."""
        scripts = Falkon.MainApplication.instance().webProfile().scripts()
        if self.script:
            scripts.remove(self.script)
        self.script = QWebEngineScript()
        self.script.setName('falkon-vim')
        self.script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        self.script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        self.script.setRunsOnSubFrames(True)  # keys still work after a click into an iframe
        with open(os.path.join(HERE, 'vim.js'), encoding='utf-8') as f:
            source = f.read()
        try:  # :root does not reach into the overlay's shadow root, :host does
            with open(COLORS, encoding='utf-8') as f:
                colors = f.read().replace(':root', ':host').replace('`', '').replace('${', '')
        except OSError:
            colors = ''
        for k, v in (('%STEP%', str(CONF['step'])), ('%HOLD%', str(CONF['hold'])), ('/*COLORS*/', colors)):
            source = source.replace(k, v)
        for path in (os.path.dirname(COLORS), COLORS):  # a file written anew drops out: its folder stays
            if os.path.exists(path) and path not in self.watch.files() + self.watch.directories():
                self.watch.addPath(path)
        self.script.setSourceCode(source)
        scripts.insert(self.script)

    def showSettings(self, parent):
        d = QDialog(parent)
        d.finished.connect(d.deleteLater)  # freed once closed and read
        d.setWindowTitle('Vim')
        form = QFormLayout(d)
        step, hold = QSpinBox(), QSpinBox()
        step.setRange(10, 500)
        step.setSuffix(' px')
        step.setValue(CONF['step'])
        hold.setRange(100, 10000)
        hold.setSingleStep(100)
        hold.setSuffix(' px/s')
        hold.setValue(CONF['hold'])
        form.addRow('Scroll step (j/k tap):', step)
        form.addRow('Scroll speed (j/k held):', hold)
        form.addRow('', QLabel('Applies on the next page load.'))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec() != QDialog.Accepted:
            return
        CONF.update(step=step.value(), hold=hold.value())
        for k, v in CONF.items():
            self.settings.setValue('Vim/' + k, v)
        self.inject()

    def unload(self):
        if self.bridge is None:
            return
        try:
            QApplication.instance().aboutToQuit.disconnect(self.quit)
        except (RuntimeError, TypeError):
            pass
        self.watch.fileChanged.disconnect()
        self.watch.directoryChanged.disconnect()
        Falkon.MainApplication.instance().webProfile().scripts().remove(self.script)
        Falkon.ExternalJsObject.unregisterExtraObject(self.bridge)
        self.bridge = None

    def testPlugin(self):
        return True


Falkon.registerPlugin(Vim())
