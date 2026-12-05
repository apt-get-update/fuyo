# Tint: the current tab and the navigation bar take the site's colour, as Ryugin takes the
# cover's, over the window's blurred glass. The colour is the favicon's most present vivid
# hue (Ryugin's dominant()), else the page's <meta name="theme-color">, else no tint.
# Strength (opacity: how much blur still shows) is the setting: Preferences > Extensions > Tint >
# Settings, kept in Falkon's extensions.ini; saturation cap and lightness are fixed.
# Under Umbriel Falkon's border takes the active window's colour, as Ryugin's: a window rule in
# ~/.config/umbriel/falkon.toml (included by config.toml), rewritten only when the colour changes.
# Not `umbriel config set`: it reloads the whole config and redraws the overview, and done on each
# focus change it got Mod+O stuck.
import colorsys
import os

import Falkon
import shiboken6
from PySide6 import QtCore
from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWebEngineCore import QWebEngineScript
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QSlider, QSpinBox, QWidget

# percent, Vivaldi-like: strength is the setting, colour (saturation cap) and lightness are fixed
STRENGTH = 80
COLOUR, LIGHTNESS = 75, 38
UMBRIEL = 'UMBRIEL_SOCKET' in os.environ
RULE = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'umbriel', 'falkon.toml')
THEME_COLOR = "(document.querySelector('meta[name=theme-color]:not([media]),meta[name=theme-color]') || {}).content || ''"


def dominant(img):
    """Most present vivid colour of a small image, by hue weighted by saturation x value."""
    bins, weight, total = 36, [0.0] * 36, [[0.0] * 3 for _ in range(36)]
    for y in range(img.height()):
        for x in range(img.width()):
            p = img.pixelColor(x, y)
            if p.alphaF() < 0.5:
                continue
            r, g, b = p.redF(), p.greenF(), p.blueF()
            h, s, v = colorsys.rgb_to_hsv(r, g, b)
            if s < 0.2 or v < 0.15:
                continue
            i, w = int(h * bins) % bins, s * v
            weight[i] += w
            total[i] = [total[i][0] + r * w, total[i][1] + g * w, total[i][2] + b * w]
    best = max(range(bins), key=weight.__getitem__)
    if weight[best] < 0.5:
        return None
    w = weight[best]
    return QColor.fromRgbF(total[best][0] / w, total[best][1] / w, total[best][2] / w)


def ink(color):
    """The site's hue at the chosen colour, lightness and strength."""
    h, s, _, _ = color.getHslF()
    return QColor.fromHslF(max(h, 0), min(s, COLOUR / 100), LIGHTNESS / 100, STRENGTH / 100)


def named(root, cls):
    return [w for w in root.findChildren(QWidget) if w.metaObject().className() == cls]


def alive(obj):
    return obj is not None and shiboken6.isValid(obj)


_colours = {}


def favicon_colour(icon):
    """dominant() of a favicon, counted once per icon (small: 16 px is plenty for a hue)."""
    key = icon.cacheKey()
    if key not in _colours:
        if len(_colours) > 256:
            _colours.clear()
        _colours[key] = dominant(icon.pixmap(16, 16).toImage())
    return _colours[key]


class Tint(Falkon.PluginInterface, QtCore.QObject):
    # Falkon makes this object without calling QObject's __init__: never connect its bound
    # methods (PySide crashes looking into it), always lambdas.
    def init(self, state, settingsPath):
        self.settings = QSettings(os.path.join(settingsPath, 'extensions.ini'), QSettings.IniFormat)
        global STRENGTH
        STRENGTH = int(self.settings.value('Tint/strength', STRENGTH))
        self.links = []
        self.windows = {}  # window -> {'nav', 'tabbars', 'view', 'view_links', 'fill'}
        app = Falkon.MainApplication.instance()
        self.conn(app.plugins().mainWindowCreated, lambda window: self.watch(window))
        self.conn(QApplication.instance().aboutToQuit, lambda: (self.cut(), self.border(gone=True)))
        self.sent = None  # border colour in the rule file ('': no rule)
        if UMBRIEL:
            self.conn(QGuiApplication.instance().focusWindowChanged, lambda _: QTimer.singleShot(100, lambda: self.border()))
        for window in app.windows():
            self.watch(window)

    def watch(self, window):
        if window in self.windows:
            return
        tw = window.tabWidget()
        self.windows[window] = {'nav': named(window, 'NavigationBar'), 'tabbars': named(tw.tabBar(), 'TabBarHelper'),
                                'view': None, 'view_links': [], 'fill': None, 'painted': False}
        self.conn(tw.currentChanged, lambda _: self.follow(window))
        self.conn(window.destroyed, lambda: self.windows.pop(window, None))
        self.follow(window)

    def follow(self, window):
        """Listen to the current tab only: its favicon and its loads."""
        w = self.windows.get(window)
        if not w or not alive(window):
            return
        view = window.weView()
        if view is not w['view']:
            self.drop_view(w)
            if view is not None:
                for signal in (view.iconChanged, view.loadFinished):
                    fn = lambda *_: self.later(window)
                    signal.connect(fn)
                    w['view_links'].append((signal, fn))
            w['view'] = view
        self.later(window)

    def drop_view(self, w):
        for signal, fn in w['view_links']:
            try:
                signal.disconnect(fn)
            except (RuntimeError, TypeError):
                pass
        w['view_links'] = []

    def later(self, window):
        QTimer.singleShot(0, lambda: self.update(window))

    def update(self, window):
        if window not in self.windows or not alive(window):
            return
        view = window.weView()
        if view is None:
            return
        color = favicon_colour(view.icon())
        if color:
            self.paint(window, color)
            return
        url = view.url()
        def got(value):
            if alive(view) and alive(window) and view.url() == url and window.weView() is view:
                c = QColor(value or '')
                self.paint(window, c if c.isValid() else None)
        view.page().runJavaScript(THEME_COLOR, QWebEngineScript.ScriptWorldId.ApplicationWorld.value, got)

    def paint(self, window, color):
        """Restyle only when the colour changes: a new stylesheet re-polishes the whole bar."""
        w = self.windows.get(window)
        if not w:
            return
        fill = ink(color) if color else None
        if w['painted'] and fill == w['fill']:
            return
        w['fill'], w['painted'] = fill, True
        for bar in w['nav']:
            pal = bar.palette()
            pal.setColor(QPalette.Window, fill or QColor(0, 0, 0, 0))
            bar.setPalette(pal)
            bar.setAutoFillBackground(fill is not None)
        css = 'QTabBar::tab:selected { background: %s; }' % fill.name(QColor.NameFormat.HexArgb) if fill else ''
        for bar in w['tabbars']:
            bar.setStyleSheet(css)
        if UMBRIEL:
            self.border()

    def border(self, gone=False):
        """Falkon's border rule: the active Falkon window's colour, focused, and darker unfocused (as
        Ryugin's). Focus going elsewhere keeps it; no colour, or Falkon gone, removes the rule."""
        fill = None
        if not gone:
            w = self.windows.get(QApplication.activeWindow())
            if w is None:
                return
            fill = w['fill']
        want = QColor(fill.red(), fill.green(), fill.blue()) if fill else None
        key = want.name() if want else ''
        if key == self.sent:
            return
        self.sent = key
        try:
            if want is None:
                os.remove(RULE)
                return
            h, s, _, _ = want.getHslF()
            dim = QColor.fromHslF(max(h, 0), s, 0.18)
            with open(RULE + '.tmp', 'w', encoding='utf-8') as f:  # whole file at once: Umbriel watches it
                f.write('# Written by Falkon (plugins/tint): its window border in the site\'s colour.\n'
                        '[[window_rule]]\nmatch.app_id = "^org\\\\.kde\\\\.falkon$"\n'
                        'border_color_focused = "%sFF"\nborder_color_unfocused = "%sFF"\n' % (want.name(), dim.name()))
            os.replace(RULE + '.tmp', RULE)
        except OSError:
            pass

    def conn(self, signal, fn):
        """Connect, and remember it: everything is cut at quit, before Python stops
        (a Qt signal into a stopped Python crashes Falkon, and its session save with it)."""
        signal.connect(fn)
        self.links.append((signal, fn))

    def cut(self):
        for signal, fn in self.links:
            try:
                signal.disconnect(fn)
            except (RuntimeError, TypeError):
                pass
        self.links = []
        for w in self.windows.values():
            self.drop_view(w)

    def unload(self):
        self.cut()
        for window in list(self.windows):
            if alive(window):
                self.paint(window, None)
        self.windows.clear()
        if UMBRIEL:
            self.border(gone=True)

    def showSettings(self, parent):
        """One slider, applied live; Cancel puts the old strength back."""
        old = STRENGTH
        d = QDialog(parent)
        d.finished.connect(d.deleteLater)  # freed once closed and read
        d.setWindowTitle('Tint')
        form = QFormLayout(d)
        def apply():
            for window, w in self.windows.items():
                w['painted'] = False  # the look changed: paint even the same colour again
                self.update(window)
        def strength(v):
            global STRENGTH
            STRENGTH = v
            apply()
        s = QSlider(Qt.Horizontal)
        s.setRange(0, 100)
        s.setValue(STRENGTH)
        s.setMinimumWidth(260)
        n = QSpinBox()
        n.setRange(0, 100)
        n.setSuffix(' %')
        n.setValue(STRENGTH)
        s.valueChanged.connect(n.setValue)
        n.valueChanged.connect(s.setValue)
        s.valueChanged.connect(strength)
        row = QHBoxLayout()
        row.addWidget(s)
        row.addWidget(n)
        form.addRow('Strength:', row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec() == QDialog.Accepted:
            self.settings.setValue('Tint/strength', STRENGTH)
        else:
            strength(old)

    def testPlugin(self):
        return True


Falkon.registerPlugin(Tint())
