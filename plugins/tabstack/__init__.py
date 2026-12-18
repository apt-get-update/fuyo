# Tab stacks, accordion style (as Vivaldi's): tabs grouped under one outline in the stack's
# colour. Folded, a stack shows one tab (its name, or the tab you last used in it) with a
# « 3 » pill and a ▸; click them (or the tab, with « open by itself ») to fan it out. Open, it
# has its outline and a ◂ at its right end to fold it (also: leaving it, za, its menu).
# Make one: drag a tab over part of another and hold it there (half a second) until that tab
# lights up, then let go; or the tab's right-click menu; or Vim (zs: stack with the next tab,
# za: open/close, zM/zR: fold/open all); or select tabs (Ctrl+click one by one, Shift+click a
# range, as in Vivaldi) and « Stack the N selected tabs » in their right-click menu. A folded stack is dragged by this plugin as one block
# (Qt's own drag cannot pass hidden tabs); every other tab keeps Falkon's sliding drag.
# Each tab carries its stack in Falkon's session data (JSON), so stacks come back with the
# session; a 'tabstackId' property on the tab mirrors the id, so lookups parse nothing.
# Tags: right-click a tab > Tags. A category matches a part of the URL (you pick which part),
# lives in the settings even with no tab open, and tags future tabs too — it never moves them.
# « Stack all tabs » groups by tag first (a group of 2+ beats a lone tag, then the most specific
# pattern wins), then by site; in a tag stack each tab is named by its most specific tag.
# Settings: Preferences > Extensions > Tab stacks. Errors: tabstack.log next to extensions.ini.
import functools
import importlib.util
import json
import os
import sys
import time
import traceback
import uuid
from collections import Counter, defaultdict

import Falkon
import shiboken6
from PySide6 import QtCore
from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox,
                               QPushButton, QRadioButton, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

KEY = 'tabstack'          # session data key
OUT = '-'                 # session data of a tab taken out of a stack: never joins again by itself
CONF = {'autoopen': 1, 'autofold': 1, 'closebuttons': 0, 'tabwidth': 200}  # 0/1, the settings; tabwidth in px
DELAY = 450  # ms a dragged tab stays over another before they stack
FALLBACK_ICON = QIcon.fromTheme('applications-internet') or QIcon.fromTheme('text-html')  # no member has a favicon
# nine pigments (nezumi, ai, bengara, kincha, matcha, sakura, fuji, asagi, kaki), then « site » (the front tab's favicon colour, as Tint
# finds it) and none (the desktop's accent: the kintsugi gold)
SWATCHES = ['#9a958c', '#5f7d95', '#a8594a', '#c69a3f', '#7d8f5a', '#c98f96', '#8f80a8', '#5f9ea0', '#c47a45']
CATS = []  # tags: [{id, name, color, patterns}], in priority order; kept in the settings
# the tag rules, pure string logic in their own file so the tests run without Falkon
_spec = importlib.util.spec_from_file_location('tabstack_rules', os.path.join(os.path.dirname(__file__), 'rules.py'))
rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rules)
PLUGIN = None
LOG = None


def log(text):
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(time.strftime('%d/%m/%Y %H:%M:%S ') + text + '\n')


def guard(fn):
    """Run fn; an error goes to the log instead of breaking the plugin."""
    @functools.wraps(fn)
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except Exception:
            log(traceback.format_exc())
    return run


def alive(obj):
    return obj is not None and shiboken6.isValid(obj)


def tab_at(tw, i):
    return tw.webTab(i) if 0 <= i < tw.count() else None


def current(tw):
    return tab_at(tw, tw.currentIndex())


def stored(tab):
    """The stack data in a tab's session data: a dict, OUT, or None."""
    raw = tab.sessionData().get(KEY)
    if raw == OUT:
        return OUT
    try:
        d = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get('id') else None


def sid(tab):
    """The tab's stack id (cheap: a property, read from the session data once)."""
    if not alive(tab):
        return None
    v = tab.property('tabstackId')
    if v is None:
        d = stored(tab)
        v = d['id'] if isinstance(d, dict) else ''
        tab.setProperty('tabstackId', v)
    return v or None


def mute(button, hidden):
    """A close button made invisible and click-through (Falkon places it with setGeometry,
    which ignores a maximum size, and shows it again by itself, so hiding does not hold)."""
    if hidden == button.property('tabstackMuted'):
        return
    button.setProperty('tabstackMuted', hidden)
    button.setAttribute(Qt.WA_TransparentForMouseEvents, hidden)
    if hidden:
        effect = QGraphicsOpacityEffect(button)
        effect.setOpacity(0)
        button.setGraphicsEffect(effect)
    else:
        button.setGraphicsEffect(None)


def contrast(c):
    return QColor('#1a1712') if c.lightnessF() > 0.55 else QColor('#f4efe4')


def rounded(rect, r):
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), r, r)
    return path


class Overlay(QWidget):
    """Drawn over the tab bar: outlines, pills, arrows, the drag target. Mouse goes through."""

    def __init__(self, helper, window):
        super().__init__(helper)
        self.window_ = window
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setGeometry(helper.rect())
        self.show()

    def paintEvent(self, _):
        if PLUGIN:
            p = QPainter(self)
            PLUGIN.paint(self.window_, self.parentWidget(), p)
            p.end()


class Filter(QtCore.QObject):
    """One per window: the tab bar's events, before Falkon sees them."""

    WATCHED = {QEvent.Resize, QEvent.ContextMenu, QEvent.MouseButtonPress, QEvent.MouseMove,
               QEvent.MouseButtonRelease, QEvent.ChildPolished}

    def __init__(self, window):
        super().__init__()
        self.window_ = window

    def eventFilter(self, obj, ev):
        if ev.type() not in self.WATCHED or PLUGIN is None:
            return False
        return bool(PLUGIN.on_event(self.window_, obj, ev))


class Editor(QFrame):
    """Name and colour of a stack: a small panel in the window (no popup surface: Wayland
    refuses popups that no click started). Enter, Escape, a colour or a click elsewhere closes it."""

    def __init__(self, plugin, key, window, at):
        super().__init__(window)
        self.plugin, self.key = plugin, key
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName('tabstackEditor')
        self.setFrameShape(QFrame.StyledPanel)
        self.setAutoFillBackground(True)
        st = plugin.stacks[key]
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 12, 14, 12)
        title = QLabel('Edit stack')
        f = title.font()
        f.setBold(True)
        title.setFont(f)
        box.addWidget(title)
        self.name = QLineEdit(st['name'])
        self.name.setPlaceholderText('Stack name')
        self.name.setMinimumWidth(260)
        self.name.textChanged.connect(lambda t: plugin.preview_name(key, t.strip()))
        self.name.returnPressed.connect(self.close)
        box.addWidget(self.name)
        row = QHBoxLayout()
        row.setSpacing(6)
        for c in SWATCHES + ['site', '']:
            b = QToolButton()
            b.setFixedSize(22, 22)
            ring = '2px solid palette(highlighted-text)' if st['color'] == c else '1px solid palette(mid)'
            look = 'border-radius: 11px; border: %s;' % ring
            if c == 'site':
                b.setText('◐')
                b.setToolTip("The site's colour")
            elif c:
                look += ' background: %s;' % c
            else:
                b.setText('⊘')
                b.setToolTip("The desktop's accent")
            b.setStyleSheet('QToolButton { %s }' % look)
            b.clicked.connect(lambda _=False, c=c: (plugin.set_attr(key, color=c), self.close()))
            row.addWidget(b)
        box.addLayout(row)
        self.adjustSize()
        self.move(window.mapFromGlobal(at))
        self.raise_()
        self.show()
        self.name.setFocus()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(ev)

    def closeEvent(self, ev):
        if PLUGIN:
            PLUGIN.set_attr(self.key, name=self.name.text().strip())
            PLUGIN.editor = None
        super().closeEvent(ev)


class Swatches(QWidget):
    """The pigment row of the stack editor, for the tag dialogs."""
    def __init__(self, color):
        super().__init__()
        self.color = color
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.buttons = {}
        for c in SWATCHES + ['site', '']:
            b = QToolButton()
            b.setFixedSize(22, 22)
            if c == 'site':
                b.setText('◐')
                b.setToolTip("The site's colour")
            elif not c:
                b.setText('⊘')
                b.setToolTip("The desktop's accent")
            b.clicked.connect(lambda _=False, c=c: self.set_color(c))
            row.addWidget(b)
            self.buttons[c] = b
        self.set_color(color)

    def set_color(self, c):
        self.color = c
        for k, b in self.buttons.items():
            ring = '2px solid palette(highlighted-text)' if k == c else '1px solid palette(mid)'
            look = 'border-radius: 11px; border: %s;' % ring
            if k and k != 'site':
                look += ' background: %s;' % k
            b.setStyleSheet('QToolButton { %s }' % look)


class CatDialog(QDialog):
    """A tag's name and colour (a new tag, or an edit)."""
    def __init__(self, parent, cat=None):
        super().__init__(parent)
        self.setWindowTitle('New tag' if cat is None else 'Edit tag')
        box = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(cat['name'] if cat else '')
        self.name.setPlaceholderText('Tag name')
        form.addRow('Name', self.name)
        self.sw = Swatches(cat['color'] if cat else 'site')
        form.addRow('Colour', self.sw)
        box.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        box.addWidget(bb)

    def accept(self):
        if not self.name.text().strip():
            self.name.setFocus()
            return
        super().accept()


class PatternsDialog(QDialog):
    """A tag's URL patterns: a '*' at the end matches anything after it. Changes apply at once."""
    def __init__(self, parent, cat):
        super().__init__(parent)
        self.cat = cat
        self.setWindowTitle('Patterns — %s' % cat['name'])
        box = QVBoxLayout(self)
        self.lst = QListWidget()
        box.addWidget(self.lst)
        row = QHBoxLayout()
        self.line = QLineEdit()
        self.line.setPlaceholderText('https://example.com/part*')
        add, rem = QPushButton('Add'), QPushButton('Remove')
        row.addWidget(self.line)
        row.addWidget(add)
        row.addWidget(rem)
        box.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        box.addWidget(bb)
        self.refresh()
        add.clicked.connect(self.add)
        self.line.returnPressed.connect(self.add)
        rem.clicked.connect(self.remove)

    def refresh(self):
        self.lst.clear()
        self.lst.addItems(self.cat['patterns'])

    def add(self):
        p = self.line.text().strip()
        if p and p not in self.cat['patterns']:
            self.cat['patterns'].append(p)
            self.line.clear()
            self.refresh()
            if PLUGIN:
                PLUGIN.save_cats()

    def remove(self):
        i = self.lst.currentRow()
        if 0 <= i < len(self.cat['patterns']):
            del self.cat['patterns'][i]
            self.refresh()
            if PLUGIN:
                PLUGIN.save_cats()


class TagDialog(QDialog):
    """Tag a tab: pick or create a category, then say which part of the URL it matches.
    The counts show what each choice catches among the open tabs; it never moves a tab."""
    def __init__(self, plugin, window, tab, cat=None, stack=None):
        super().__init__(window)
        self.plugin, self.window_, self.tab, self.stack = plugin, window, tab, stack
        self.setWindowTitle('Save stack as tag' if stack else 'Tag a tab')
        url = plugin.tab_url(tab)
        box = QVBoxLayout(self)
        form = QFormLayout()
        self.cat = QComboBox()
        self.cat.addItem('New tag…')
        for c in CATS:
            self.cat.addItem(c['name'])
        if cat is not None:
            self.cat.setCurrentIndex(CATS.index(cat) + 1)
        form.addRow('Category', self.cat)
        self.name = QLineEdit()
        self.name.setPlaceholderText('Tag name')
        if stack:
            self.name.setText(plugin.stacks[stack]['name'])
        form.addRow('Name', self.name)
        color = cat['color'] if cat else (plugin.stacks[stack]['color'] if stack else 'site')
        self.sw = Swatches(color)
        form.addRow('Colour', self.sw)
        box.addLayout(form)
        self.radios = []
        if not stack:  # a lone tab asks its scope; a stack already defines its own
            box.addWidget(QLabel('Match which part of the URL?'))
            self.group = QButtonGroup(self)
            urls = [plugin.tab_url(t) for t in plugin.tabs(window)]
            default = 0
            for i, (label, pattern) in enumerate(rules.scopes(url)):
                n = sum(1 for u in urls if rules.matches(pattern, u))
                r = QRadioButton('%s  (%d open tabs)' % (label, n))
                r.setToolTip(pattern)
                self.group.addButton(r, i)
                box.addWidget(r)
                self.radios.append((r, pattern))
                if n >= 2 and default == 0:
                    default = i  # the most specific scope that already catches a group
            self.custom = QLineEdit()
            self.custom.setPlaceholderText('https://example.com/part*  (* = anything after)')
            r = QRadioButton('Custom pattern')
            self.group.addButton(r, len(self.radios))
            box.addWidget(r)
            box.addWidget(self.custom)
            self.custom_radio = r
            self.custom.textChanged.connect(self.custom_count)
            self.group.buttons()[default].setChecked(True)
        self.cat.currentIndexChanged.connect(self.sync_name)
        self.sync_name()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        box.addWidget(bb)
        self.adjustSize()  # fit the content: 3 rows for a stack, the scope list for a tab

    def sync_name(self):
        new = self.cat.currentIndex() == 0
        self.name.setEnabled(new)
        self.sw.setEnabled(new)
        if new and not self.name.text():
            host = self.tab.url().host()
            self.name.setText(host.split('.')[0] if host else '')

    def custom_count(self, text):
        n = sum(1 for t in self.plugin.tabs(self.window_)
                if text and rules.matches(text, self.plugin.tab_url(t)))
        self.custom_radio.setText('Custom pattern  (%d open tabs)' % n)

    def accept(self):
        i = self.cat.currentIndex()
        if self.stack:  # the bridge: name + colour only; the stack defines its own scope
            name = self.name.text().strip()
            if i == 0 and not name:
                self.name.setFocus()
                return
            self.plugin.save_stack_tag(self.window_, self.stack, name, self.sw.color,
                                       CATS[i - 1] if i else None)
            super().accept()
            return
        btn = self.group.checkedId()
        pattern = self.custom.text().strip() if btn == len(self.radios) else self.radios[btn][1]
        if not pattern:
            self.custom.setFocus()
            return
        if i == 0:
            name = self.name.text().strip()
            if not name:
                self.name.setFocus()
                return
            cat = {'id': uuid.uuid4().hex[:8], 'name': name, 'color': self.sw.color, 'patterns': []}
            CATS.append(cat)
        else:
            cat = CATS[i - 1]
        if pattern not in cat['patterns']:
            cat['patterns'].append(pattern)
        self.plugin.save_cats()
        super().accept()


class TabStack(Falkon.PluginInterface, QtCore.QObject):
    # Falkon makes this object without calling QObject's __init__: never connect its bound
    # methods (PySide crashes looking into it), always lambdas.
    def init(self, state, settingsPath):
        global PLUGIN, LOG
        PLUGIN = self
        LOG = os.path.join(settingsPath, 'tabstack.log')
        self.settings = QSettings(os.path.join(settingsPath, 'extensions.ini'), QSettings.IniFormat)
        for k, v in CONF.items():
            CONF[k] = int(self.settings.value('TabStack/' + k, v))
        try:
            CATS[:] = json.loads(self.settings.value('TabStack/categories', '[]'))
        except (TypeError, ValueError):
            CATS[:] = []
        self.stacks = {}      # id -> {name, color, open, auto, front}
        self.links = []       # app and window connections, cut at quit
        self.tab_links = {}   # tab -> its connections, cut at quit, dropped when it closes
        self.editor = None
        self.windows = {}     # window -> state dict (see watch)
        self.font = None
        app = Falkon.MainApplication.instance()
        self.conn(app.plugins().mainWindowCreated, lambda window: self.watch(window))
        # everything that calls into Python goes before Python stops, or Falkon crashes at exit
        self.conn(QApplication.instance().aboutToQuit, lambda: self.unload())
        self.conn(QApplication.instance().focusChanged, lambda old, new: self.focus_moved(new))
        for window in app.windows():
            self.watch(window)
        self.set_tab_width()

    def unload(self):
        global PLUGIN
        if PLUGIN is None:
            return
        self.cut()
        if alive(self.editor):
            shiboken6.delete(self.editor)
        self.editor = None
        for window, w in list(self.windows.items()):
            if not alive(window):
                continue
            tw = window.tabWidget()
            for i in range(tw.count()):
                tab = tw.webTab(i)
                self.show_tab(w, tw, i, True)
                if tab.property('tabstackRenamed'):
                    tw.tabBar().setTabText(i, tab.title())
                tab.setProperty('tabstackRenamed', None)
                tab.setProperty('tabstackId', None)
            self.close_buttons(w, True)
            w['helper'].removeEventFilter(w['filter'])
            shiboken6.delete(w['overlay'])  # now: at quit no event loop is left for deleteLater
        self.windows.clear()
        self.stacks.clear()  # drop the tab wrappers: PyFalkon's quit GC invalidates them late
        PLUGIN = None

    def testPlugin(self):
        return True

    def conn(self, signal, fn, tab=None):
        signal.connect(fn)
        (self.tab_links.setdefault(tab, []) if tab is not None else self.links).append((signal, fn))

    def cut(self):
        for signal, fn in self.links + [l for ls in self.tab_links.values() for l in ls]:
            try:
                signal.disconnect(fn)
            except (RuntimeError, TypeError):
                pass
        self.links, self.tab_links = [], {}

    # --- windows and tabs ---
    @guard
    def watch(self, window):
        tw = window.tabWidget()
        bar = tw.tabBar()
        helper = next((c for c in bar.findChildren(QWidget) if c.metaObject().className() == 'TabBarHelper'), None)
        if helper is None or window in self.windows:
            return  # (ComboTabBar makes the unpinned bar first, the pinned one second)
        w = self.windows[window] = {
            'helper': helper,
            'overlay': Overlay(helper, window), 'filter': Filter(window),
            'timer': QTimer(), 'hold': QTimer(), 'watchdog': QTimer(),
            'groups': {}, 'heads': {}, 'labels': {}, 'hits': {}, 'icons': {}, 'drag': None, 'own': None, 'cand': None, 'target': None,
            'selected': [], 'anchor': None, 'eat_release': False}
        w['timer'].setSingleShot(True)
        w['timer'].timeout.connect(lambda: self.apply(window))
        w['hold'].setSingleShot(True)
        w['hold'].timeout.connect(lambda: self.arm(window))
        w['watchdog'].setInterval(200)
        w['watchdog'].timeout.connect(lambda: self.check_drag(window))
        helper.installEventFilter(w['filter'])
        self.conn(tw.currentChanged, lambda _: self.current_changed(window))
        self.conn(tw.tabInserted, lambda i: self.inserted_soon(window, i))
        self.conn(tw.tabRemoved, lambda _: self.later(window))
        self.conn(tw.tabMoved, lambda *_: self.later(window))
        self.conn(tw.changed, lambda: self.later(window))
        self.conn(window.destroyed, lambda: self.windows.pop(window, None))
        self.conn(bar.moveAddTabButton, lambda _: self.place_add_button(window))
        for i in range(tw.count()):
            self.hook(tw.webTab(i))
        self.close_buttons(w, CONF['closebuttons'])
        self.later(window)
        QTimer.singleShot(1500, lambda: self.later(window))  # after the session's tabs come back

    def hook(self, tab):
        """Title, icon and URL changes redraw the bar of whatever window holds the tab then."""
        if tab is None or tab in self.tab_links:
            return
        redraw = lambda *_: self.later(tab.browserWindow()) if alive(tab) else None
        self.conn(tab.titleChanged, redraw, tab)
        self.conn(tab.iconChanged, redraw, tab)
        view = tab.webView()
        if view is not None:
            self.conn(view.urlChanged, redraw, tab)  # a new URL may change the tab's tags

    def inserted_soon(self, window, i):
        tab = tab_at(window.tabWidget(), i)  # now: the index may mean another tab later
        self.hook(tab)
        QTimer.singleShot(0, lambda: self.inserted(window, tab))

    def later(self, window):
        w = self.windows.get(window)
        if not w:
            return
        if w['drag'] and not QApplication.mouseButtons() & Qt.LeftButton:
            self.finish(window)  # its release went elsewhere: never stay frozen
        if not (w['drag'] and w['drag']['active']):
            w['timer'].start()

    def tabs(self, window):
        tw = window.tabWidget()
        return [tw.webTab(i) for i in range(tw.count())]

    def groups(self, window):
        """id -> its tabs in bar order, for the stacks of this window."""
        g = defaultdict(list)
        for t in self.tabs(window):
            s = sid(t)
            if s:
                g[s].append(t)
        return g

    def members(self, window, key):
        return self.groups(window).get(key, [])

    def payload(self, key):
        st = self.stacks[key]
        return json.dumps({'id': key, 'name': st['name'], 'color': st['color'], 'open': st['open'],
                           'keep': st['keep']})

    def join(self, tab, key):
        tab.setSessionData(KEY, self.payload(key))
        tab.setProperty('tabstackId', key)

    def leave(self, tab):
        tab.setSessionData(KEY, OUT)
        tab.setProperty('tabstackId', '')

    def save(self, key):
        """Write the stack's data into each member (Falkon keeps it in the session)."""
        data = self.payload(key)
        for window in self.windows:
            for t in self.members(window, key):
                t.setSessionData(KEY, data)

    def new_stack(self, name='', color='site', opened=True):  # site: one hue with Tint's tab
        return self.register(uuid.uuid4().hex[:8], name, color, opened)

    def register(self, key, name='', color='', opened=True, keep=False):
        """keep: the stack stays even with one tab (another plugin's, as the agent's)."""
        self.stacks[key] = {'name': name, 'color': color, 'open': opened, 'auto': False,
                            'front': None, 'keep': keep}
        return key

    def set_attr(self, key, **kw):
        if key in self.stacks:
            self.stacks[key].update(kw)
            self.save(key)
            for window in self.windows:
                self.later(window)

    def preview_name(self, key, name):
        """While typing: shown at once, saved when the editor closes."""
        if key in self.stacks:
            self.stacks[key]['name'] = name
            for window in self.windows:
                self.later(window)

    def move_tabs(self, window, tabs, before):
        """Put tabs, in order, just before `before` (None: at the end)."""
        tw = window.tabWidget()
        for t in tabs:
            cur = t.tabIndex()
            if before is None:
                to = tw.count() - 1
            else:
                b = before.tabIndex()
                to = b - 1 if cur < b else b
            if cur != to:
                tw.moveTab(cur, to)

    def after(self, window, key):
        """The tab right after a stack, or None at the end."""
        tw = window.tabWidget()
        ms = self.members(window, key)
        return tab_at(tw, ms[-1].tabIndex() + 1) if ms else None

    # --- the one place that makes the bar match the stacks ---
    @guard
    def apply(self, window):
        w = self.windows.get(window)
        if not w or not alive(window):
            return
        self.set_tab_width()  # Falkon re-inits its metrics after plugins load: re-assert our width
        tw, bar = window.tabWidget(), window.tabWidget().tabBar()
        self.tab_links = {t: ls for t, ls in self.tab_links.items() if alive(t)}
        tabs = self.tabs(window)
        for t in tabs:
            self.hook(t)
            s = sid(t)
            if s and s not in self.stacks:  # a restored session's stack
                d = stored(t) if isinstance(stored(t), dict) else {}
                self.register(s, d.get('name', ''), d.get('color', ''), d.get('open', True), d.get('keep', False))
            if s and t.isPinned():
                self.leave(t)
        for c in CATS:  # a tag's name and colour lead its stack
            st = self.stacks.get(c['id'])
            if st and (st['name'], st['color']) != (c['name'], c['color']):
                st['name'], st['color'] = c['name'], c['color']
                self.save(c['id'])
        g = self.groups(window)
        # a folded stack whose front tab moved alone (a drag out of the window, Falkon's moves):
        # the others follow it
        for key, ms in g.items():
            st, front = self.stacks[key], self.stacks[key]['front']
            if st['open'] or front not in ms or len(ms) < 2:
                continue
            if ms[-1].tabIndex() - ms[0].tabIndex() == len(ms) - 1:
                continue
            k = ms.index(front)
            self.move_tabs(window, ms[:k], front)
            rest = [t for t in self.tabs(window)[front.tabIndex() + 1:] if t not in ms]
            self.move_tabs(window, ms[k + 1:], rest[0] if rest else None)
        tabs = self.tabs(window)
        # a stack keeps its longest unbroken run; under two tabs it ends
        runs = defaultdict(list)
        prev, run = None, []
        for t in tabs + [None]:
            s = sid(t)
            if s != prev and run:
                runs[prev].append(run)
                run = []
            if s:
                run.append(t)
            prev = s
        for key, rs in runs.items():
            front = self.stacks[key]['front']
            best = max(rs, key=lambda r: (len(r), front in r))
            for r in rs:
                if r is not best or len(best) < 2 and not self.stacks[key]['keep']:
                    for t in r:
                        self.leave(t)
        self.stacks = {k: v for k, v in self.stacks.items()
                       if k in runs or any(k in ww['groups'] for wn, ww in self.windows.items() if wn is not window)}
        # visibility, the folded stack's name, the heads (where the pill and arrow go)
        g = self.groups(window)
        cur = current(tw)
        heads = {}
        for key, ms in g.items():
            st = self.stacks[key]
            if st['front'] not in ms:
                st['front'] = cur if cur in ms else ms[0]
            heads[key] = ms[-1] if st['open'] else st['front']
        labels = {}
        for i, t in enumerate(tabs):
            st = self.stacks.get(sid(t))
            show = not st or st['open'] or t is st['front']
            text = None
            if st and not st['open'] and show:  # folded: its label is drawn centred (paint)
                key = sid(t)
                labels[key] = st['name'] or t.url().host() or t.title()  # tag name, else site name
                text = ''
                if t.icon().isNull():  # Falkon's button shows the front's own icon; fill only an empty slot
                    old = w['icons'].get(key)
                    if old is None or old.cacheKey() == FALLBACK_ICON.cacheKey():  # favicons arrive late: retry
                        icon = next((m.icon() for m in g[key] if not m.icon().isNull()), QIcon())
                        w['icons'][key] = icon if not icon.isNull() else FALLBACK_ICON
                else:
                    w['icons'].pop(key, None)  # the front has one: never draw it twice
            elif st and st['open']:
                w['icons'].pop(sid(t), None)  # open: Falkon's favicon button shows; children keep their own titles
            if text is not None:
                if bar.tabText(i) != text:
                    bar.setTabText(i, text)
                t.setProperty('tabstackRenamed', True)
            elif t.property('tabstackRenamed'):
                bar.setTabText(i, t.title())
                t.setProperty('tabstackRenamed', None)
            self.show_tab(w, tw, i, show)
        w['groups'], w['heads'], w['labels'] = dict(g), heads, labels
        self.place_add_button(window)
        w['overlay'].setGeometry(w['helper'].rect())
        w['overlay'].raise_()
        # repaint only when what the overlay draws changed: a title or icon change repaints the bar already
        look = (w['helper'].size(), CONF['closebuttons'], tuple((k, tuple(t.tabIndex() for t in ms), self.stacks[k]['open'],
                                           self.color(window, k).rgba(), labels.get(k)) for k, ms in g.items()))
        if look != w.get('look'):
            w['look'] = look
            w['overlay'].update()

    def show_tab(self, w, tw, i, show):
        p = tw.pinnedTabsCount()
        h = w['helper']
        if i >= p and h.isTabVisible(i - p) != show:
            # hiding QTabBar's current index picks another one, and Falkon would follow it
            # (even away from an active pinned tab): keep the bar quiet meanwhile
            h.blockSignals(True)
            h.setTabVisible(i - p, show)
            h.blockSignals(False)

    @guard
    def place_add_button(self, window):
        """Falkon puts « + » after (tab count × tab width), hidden tabs included, so each folded
        tab pushed it further away: put it back right after the last tab you can see. (Falkon
        sends it again on each relayout; this runs right after.)"""
        w = self.windows.get(window)
        if not w or not alive(window):
            return
        tw, h = window.tabWidget(), w['helper']
        bar = tw.tabBar()
        if bar.isMainBarOverflowed() or all(h.isTabVisible(j) for j in range(h.count())):
            return
        right = max((h.tabRect(j).right() for j in range(h.count()) if h.isTabVisible(j)), default=-1)
        tw.moveAddTabButton(h.mapTo(bar, QPoint(right + 1, 0)).x())

    def close_buttons(self, w, shown):
        """Falkon puts close buttons back by itself (always one on the current tab), so they
        are muted instead: now, and each new one as it comes (ChildPolished)."""
        for b in w['helper'].findChildren(QWidget):
            if b.metaObject().className() == 'CloseButton':
                mute(b, not shown)

    @guard
    def current_changed(self, window):
        w = self.windows.get(window)
        if not w:
            return
        cur = current(window.tabWidget())
        csid = sid(cur)
        pressed = w['drag'] is not None or w['own'] is not None
        for key in self.groups(window):
            st = self.stacks.get(key)
            if not st:
                continue
            if key == csid:
                st['front'] = cur
                if not st['open'] and CONF['autoopen'] and not pressed:
                    st['open'], st['auto'] = True, True
                    self.save(key)
            elif st['auto'] or (st['open'] and CONF['autofold'] and not pressed):
                # leaving a stack folds it back (setting): fewer tabs shown, more room for the active one
                st['open'], st['auto'] = False, False
                self.save(key)
        self.later(window)

    @guard
    def inserted(self, window, tab):
        """A new tab: opened from a stacked tab, it joins that stack (setting); else, put down
        inside a stack, it goes after it."""
        if not alive(tab) or tab.browserWindow() is not window:
            return
        if tab.sessionData().get(KEY):  # restored, or moved with its data
            self.later(window)
            return
        tw = window.tabWidget()
        parent = tab.parentTab()
        psid = sid(parent)
        if psid and alive(parent) and parent.browserWindow() is window:
            ms = self.members(window, psid)
            self.join(tab, psid)
            if ms and not ms[0].tabIndex() <= tab.tabIndex() <= ms[-1].tabIndex() + 1:
                nxt = tab_at(tw, ms[-1].tabIndex() + 1)
                self.move_tabs(window, [tab], nxt if nxt is not tab else None)
        else:
            i = tab.tabIndex()
            s = sid(tab_at(tw, i - 1))
            if s and s == sid(tab_at(tw, i + 1)):
                self.move_tabs(window, [tab], self.after(window, s))
        self.later(window)

    # --- actions (menu, Vim, drag) ---
    def stack_with(self, window, moving, target):
        """moving (tabs) joins target's stack, or both make a new one; moving lands after it."""
        key = sid(target)
        if not key:
            key = self.new_stack(target.url().host(), 'site')  # a site group is named by its site
            self.join(target, key)
        before = self.after(window, key)
        while before in moving:
            before = tab_at(window.tabWidget(), before.tabIndex() + 1)
        self.move_tabs(window, moving, before)
        for t in moving:
            self.join(t, key)
        self.stacks[key]['open'] = True
        self.save(key)
        self.apply(window)

    def block(self, window, tab):
        """What a move carries: a folded stack as a whole, else the tab."""
        st = self.stacks.get(sid(tab))
        return self.members(window, sid(tab)) if st and not st['open'] else [tab]

    def toggle(self, window, key, state=None):
        st = self.stacks.get(key)
        if st:
            st['open'] = (not st['open']) if state is None else state
            st['auto'] = False
            self.save(key)
            self.apply(window)

    def ungroup(self, window, key):
        for t in self.members(window, key):
            self.leave(t)
        self.apply(window)

    def close_stack(self, window, key):
        tw = window.tabWidget()
        for t in reversed(self.members(window, key)):
            tw.closeTab(t.tabIndex())

    def copy_urls(self, tabs):
        """The URLs of these tabs, one per line, in bar order — to the clipboard."""
        tabs = sorted((t for t in tabs if alive(t)), key=lambda t: t.tabIndex())
        QApplication.clipboard().setText('\n'.join(t.url().toString() for t in tabs))

    def set_tab_width(self):
        """Falkon caps every tab at 100px once the bar is crowded (TabBarTabMetrics, a global
        QObject): the stack name then has ~20px left and elides to « … ». Raise that cap so
        names fit; the bar scrolls more, which it already does with many tabs."""
        m = next((w for w in QApplication.topLevelWidgets()
                  if w.metaObject().className() == 'TabBarTabMetrics'), None)
        if not m:
            return
        w = CONF['tabwidth']
        want = {'overflowedWidth': w, 'normalMinWidth': w,
                'activeMinWidth': w + 60, 'normalMaxWidth': max(250, w)}  # the active tab keeps a little more room
        if all(m.property(k) == v for k, v in want.items()):
            return
        for k, v in want.items():
            m.setProperty(k, v)
        for window in Falkon.MainApplication.instance().windows():
            if alive(window):
                window.tabWidget().tabBar().setUpLayout()

    def same_site(self, window, tab):
        host = tab.url().host()
        return [t for t in self.tabs(window) if t is not tab and not t.isPinned() and host and t.url().host() == host]

    # --- tags: categories with URL patterns, kept in the settings ---
    def save_cats(self):
        self.settings.setValue('TabStack/categories', json.dumps(CATS))
        self.settings.sync()
        for window in self.windows:
            self.later(window)

    def cat_by_id(self, key):
        return next((c for c in CATS if c['id'] == key), None)

    def tab_url(self, tab):
        return tab.url().toString().split('#', 1)[0]

    def tab_label(self, tab):
        """The tab's most specific tag name, or None."""
        url = self.tab_url(tab)
        ms = rules.tab_cats(url, CATS)
        if not ms:
            return None
        c = max(ms, key=lambda c: max(rules.specificity(p) for p in c['patterns'] if rules.matches(p, url)))
        return c['name']

    def free_tabs(self, window):
        """Tabs a regroup may move: not pinned, not in another plugin's kept stack (the agent's)."""
        catids = {c['id'] for c in CATS}
        out = []
        for t in self.tabs(window):
            st = self.stacks.get(sid(t))
            if not t.isPinned() and not (st and st['keep'] and sid(t) not in catids):
                out.append(t)
        return out

    def tag_stack(self, window, cat, ms):
        """Put these tabs in the category's stack (its id is the stack's), at the bar's end."""
        key = cat['id']
        if key not in self.stacks:
            self.register(key, cat['name'], cat['color'], keep=True)
        self.move_tabs(window, ms, None)
        for t in ms:
            self.join(t, key)
        self.stacks[key]['open'] = True
        self.save(key)

    def group_tag(self, window, key):
        """One tag, chosen in the menu: every free tab it matches joins its stack."""
        cat = self.cat_by_id(key)
        if not cat:
            return
        ms = [t for t in self.free_tabs(window)
              if any(rules.matches(p, self.tab_url(t)) for p in cat['patterns'])]
        if ms:
            self.tag_stack(window, cat, ms)
            self.apply(window)

    def save_stack_tag(self, window, key, name, color, cat=None):
        """The bridge: a stack becomes a tag under its own id, so it outlives its tabs.
        Its scope is the stack's own: the common scope covering every tab, else each tab's
        page. Picking an existing tag moves the stack's tabs into it instead."""
        pats = rules.stack_patterns([self.tab_url(t) for t in self.members(window, key)])
        if cat is None:
            cat = {'id': key, 'name': name, 'color': color, 'patterns': []}
            CATS.append(cat)
            self.set_attr(key, name=name, color=color, keep=True)  # name/colour now; a tag stack stays with one tab
        for p in pats:
            if p not in cat['patterns']:
                cat['patterns'].append(p)
        self.save_cats()
        if cat['id'] != key:
            self.tag_stack(window, cat, self.members(window, key))
            self.apply(window)

    def stack_all(self, window):
        """Every free tab: its winning tag's stack first (category order), then the rest by site."""
        tabs = self.free_tabs(window)
        for t in tabs:  # a clean rebuild: the old stacks go
            if sid(t):
                self.leave(t)
        urls = {t: self.tab_url(t) for t in tabs}
        counts = Counter(c['id'] for t in tabs for c in rules.tab_cats(urls[t], CATS))
        placed, loose = defaultdict(list), []
        for t in tabs:
            c = rules.best_cat(urls[t], CATS, counts)
            if c:
                placed[c['id']].append(t)
            else:
                loose.append(t)
        for c in CATS:
            if placed[c['id']]:
                self.tag_stack(window, c, placed[c['id']])
        sites = defaultdict(list)
        for t in loose:
            if t.url().host():
                sites[t.url().host()].append(t)
        for host, ms in sites.items():
            if len(ms) >= 2:
                key = self.new_stack(host, 'site')
                self.move_tabs(window, ms, None)
                for t in ms:
                    self.join(t, key)
                self.stacks[key]['open'] = True
                self.save(key)
        self.apply(window)

    def tag_dialog(self, window, tab, cat=None):
        d = TagDialog(self, window, tab, cat)
        d.finished.connect(d.deleteLater)
        d.exec()

    def stack_to_tag(self, window, key):
        ms = self.members(window, key)
        if not ms:
            return
        front = self.stacks[key]['front']
        d = TagDialog(self, window, front if alive(front) else ms[0], stack=key)
        d.finished.connect(d.deleteLater)
        d.exec()

    def tag_toggled(self, window, tab, cat, on):
        """A tag ticked in the menu: add a pattern (the dialog asks which part of the URL);
        unticked: drop the patterns that match this tab."""
        if not on:
            self.tag_dialog(window, tab, cat)
            return
        url = self.tab_url(tab)
        hit = [p for p in cat['patterns'] if rules.matches(p, url)]
        others = sum(1 for t in self.tabs(window)
                     if t is not tab and any(rules.matches(p, self.tab_url(t)) for p in hit))
        msg = 'Remove the tag "%s" from this tab?' % cat['name']
        if others:
            msg += '\n%d other open tabs match the same pattern and lose the tag too.' % others
        if QMessageBox.question(window, 'Remove tag', msg) == QMessageBox.Yes:
            cat['patterns'] = [p for p in cat['patterns'] if p not in hit]
            self.save_cats()

    def cat_new(self, parent):
        d = CatDialog(parent)
        d.finished.connect(d.deleteLater)
        if d.exec() == QDialog.Accepted:
            CATS.append({'id': uuid.uuid4().hex[:8], 'name': d.name.text().strip(),
                         'color': d.sw.color, 'patterns': []})
            self.save_cats()

    def cat_edit(self, parent, cat):
        d = CatDialog(parent, cat)
        d.finished.connect(d.deleteLater)
        if d.exec() == QDialog.Accepted:
            cat['name'], cat['color'] = d.name.text().strip(), d.sw.color
            if cat['id'] in self.stacks:
                self.set_attr(cat['id'], name=cat['name'], color=cat['color'])
            self.save_cats()

    def cat_patterns(self, parent, cat):
        d = PatternsDialog(parent, cat)
        d.finished.connect(d.deleteLater)
        d.exec()

    def cat_delete(self, parent, cat):
        if QMessageBox.question(parent, 'Delete tag',
                                'Delete the tag "%s"? Its tabs stay open.' % cat['name']) != QMessageBox.Yes:
            return
        for window in self.windows:
            if cat['id'] in self.groups(window):
                self.ungroup(window, cat['id'])
        CATS.remove(cat)
        self.save_cats()

    def cats_refresh(self):
        self.cats_list.clear()
        self.cats_list.addItems(c['name'] for c in CATS)

    def cat_pick(self, parent, fn):
        i = self.cats_list.currentRow()
        if 0 <= i < len(CATS):
            fn(parent, CATS[i])
            self.cats_refresh()

    def cat_move(self, step):
        i = self.cats_list.currentRow()
        j = i + step
        if 0 <= i < len(CATS) and 0 <= j < len(CATS):
            CATS[i], CATS[j] = CATS[j], CATS[i]
            self.save_cats()
            self.cats_refresh()
            self.cats_list.setCurrentRow(j)

    def edit(self, window, key):
        w = self.windows.get(window)
        head = w and w['heads'].get(key)
        if not alive(head):
            return
        if alive(self.editor):
            self.editor.close()
        r = w['helper'].tabRect(head.tabIndex() - window.tabWidget().pinnedTabsCount())
        self.editor = Editor(self, key, window, w['helper'].mapToGlobal(r.bottomLeft()) + QPoint(0, 6))

    def focus_moved(self, new):
        ed = self.editor
        if alive(ed) and (new is None or not ed.isAncestorOf(new)):
            ed.close()

    @guard
    def command(self, name):
        """Vim keys: toggle (za), close-all (zM), open-all (zR), next (zs)."""
        window = Falkon.MainApplication.instance().getWindow()
        if window not in self.windows:
            return
        tw = window.tabWidget()
        cur = current(tw)
        key = sid(cur)
        if name == 'toggle' and key:
            self.toggle(window, key)
        elif name in ('close-all', 'open-all'):
            for k in self.groups(window):
                if k in self.stacks:
                    self.stacks[k]['open'], self.stacks[k]['auto'] = name == 'open-all', False
                    self.save(k)
            self.apply(window)
        elif name == 'next' and cur and not cur.isPinned():
            nxt = tab_at(tw, cur.tabIndex() + 1)
            if nxt and not nxt.isPinned() and (not key or sid(nxt) != key):
                self.stack_with(window, self.block(window, nxt), cur)
        elif name == 'stack-all':
            self.stack_all(window)

    def select(self, window, tab, range_=False):
        """Ctrl+click: one tab in or out of the selection. Shift+click: every tab you can see from
        the last one clicked (else the current tab) to this one."""
        w, tw = self.windows[window], window.tabWidget()
        sel = [t for t in w['selected'] if alive(t) and t.browserWindow() is window]
        if range_:
            anchor = w['anchor'] if alive(w['anchor']) and w['anchor'].browserWindow() is window else current(tw)
            a, b = sorted((anchor.tabIndex(), tab.tabIndex()))
            off, h = tw.pinnedTabsCount(), w['helper']
            for i in range(a, b + 1):
                t = tw.webTab(i)
                if i >= off and h.isTabVisible(i - off) and t not in sel:
                    sel.append(t)
        else:
            if tab in sel:
                sel.remove(tab)
            else:
                sel.append(tab)
            w['anchor'] = tab
        w['selected'] = sorted((t for t in sel if not t.isPinned()), key=lambda t: t.tabIndex())
        w['overlay'].update()

    def clear_selection(self, window):
        w = self.windows[window]
        if w['selected']:
            w['selected'] = []
            w['overlay'].update()

    def stack_selected(self, window):
        """The selected tabs (a folded stack counts whole) stack on the first of them."""
        w = self.windows[window]
        sel = [t for t in w['selected'] if alive(t) and t.browserWindow() is window]
        self.clear_selection(window)
        if len(sel) < 2:
            return
        target, moving = sel[0], []
        for t in sel[1:]:
            for m in self.block(window, t):
                if m not in moving and m is not target and (not sid(target) or sid(m) != sid(target)):
                    moving.append(m)
        if moving:
            self.stack_with(window, moving, target)

    def show_menu(self, window, tab, at):
        """Falkon's own tab menu (as its TabBar makes it), with the stack entries added. Shown
        from the event loop, not inside the event filter: the menu can close tabs."""
        if not alive(tab) or window not in self.windows:
            return
        try:
            menu = Falkon.TabContextMenu(tab.tabIndex(), window, Falkon.TabContextMenu.DefaultOptions)
        except (TypeError, AttributeError):
            menu = Falkon.TabContextMenu(tab.tabIndex(), window)
        self.fill_menu(menu, window, tab)
        menu.exec(at)
        menu.deleteLater()

    def fill_menu(self, menu, window, tab):
        if tab.isPinned():
            return
        tw = window.tabWidget()
        key = sid(tab)
        st = self.stacks.get(key)
        menu.addSeparator()
        sel = [t for t in self.windows[window]['selected'] if alive(t)]
        if len(sel) >= 2 and tab in sel:
            menu.addAction('Stack the %d selected tabs' % len(sel), lambda: self.stack_selected(window))
            menu.addAction('Copy %d URLs' % len(sel), lambda: self.copy_urls(sel))
        elif st:
            ms = self.members(window, key)
            menu.addAction('Copy stack URLs (%d)' % len(ms), lambda: self.copy_urls(ms))
        else:
            menu.addAction('Copy URL', lambda: self.copy_urls([tab]))
        url = self.tab_url(tab)
        for c in rules.tab_cats(url, CATS):
            n = sum(1 for t in self.free_tabs(window)
                    if any(rules.matches(p, self.tab_url(t)) for p in c['patterns']))
            menu.addAction('Group "%s" tabs (%d)' % (c['name'], n), lambda c=c: self.group_tag(window, c['id']))
        sub = QMenu('Tags', menu)
        for c in CATS:
            on = any(rules.matches(p, url) for p in c['patterns'])
            a = sub.addAction(c['name'])
            a.setCheckable(True)
            a.setChecked(on)
            a.triggered.connect(lambda checked=False, c=c, on=on: self.tag_toggled(window, tab, c, on))
        if CATS:
            sub.addSeparator()
        sub.addAction('New tag…', lambda: self.tag_dialog(window, tab))
        sub.addAction('Manage tags…', lambda: self.showSettings(window))
        menu.addMenu(sub)
        menu.addAction('Stack all tabs (tags, then sites)', lambda: self.stack_all(window))
        if st:
            menu.addAction('Edit stack…', lambda: self.edit(window, key))
            if key not in {c['id'] for c in CATS}:
                menu.addAction('Save stack as tag…', lambda: self.stack_to_tag(window, key))
            menu.addAction('Fold stack' if st['open'] else 'Open stack', lambda: self.toggle(window, key))
            if st['open']:
                menu.addAction('Take out of stack', lambda: (self.move_tabs(window, [tab], self.after(window, key)),
                                                             self.leave(tab), self.apply(window)))
            menu.addAction('Ungroup stack', lambda: self.ungroup(window, key))
            menu.addAction('Close stack (%d tabs)' % len(self.members(window, key)), lambda: self.close_stack(window, key))
            return
        nxt = tab_at(tw, tab.tabIndex() + 1)
        if nxt and not nxt.isPinned():
            menu.addAction('Stack with next tab', lambda: self.stack_with(window, self.block(window, nxt), tab))
        same = self.same_site(window, tab)
        if same:
            menu.addAction('Stack tabs of this site', lambda: self.stack_with(window, same, tab))
        g = self.groups(window)
        if g:
            sub = QMenu('Add to stack', menu)
            for k, ms in g.items():
                name = self.stacks[k]['name'] if k in self.stacks else ''
                sub.addAction(name or ms[0].title(), lambda k=k: self.stack_with(window, [tab], self.members(window, k)[-1]))
            menu.addMenu(sub)

    # --- drawing ---
    def color(self, window, key):
        st = self.stacks[key]
        accent = window.palette().highlight().color()
        if st['color'] == 'site':
            tint, front = sys.modules.get('tint'), st['front']
            if tint and alive(front):  # Tint's colour of the favicon: one count, one hue for both
                site = tint.favicon_colour(front.icon())
                if site:
                    return QColor(site)
            return accent
        return QColor(st['color']) if st['color'] else accent

    @guard
    def paint(self, window, helper, p):
        w = self.windows.get(window)
        if not w:
            return
        p.setRenderHint(QPainter.Antialiasing)
        if self.font is None:
            self.font = QFont(p.font())
            self.font.setPointSizeF(self.font.pointSizeF() * 0.82)
            self.font.setBold(True)
        p.setFont(self.font)
        off = window.tabWidget().pinnedTabsCount()
        rect = lambda t: helper.tabRect(t.tabIndex() - off)
        target = w['target']
        active_key = sid(target) if alive(target) else None
        hits = {}
        for key, ms in w['groups'].items():
            ms = [t for t in ms if alive(t)]
            rects = [r for r in map(rect, ms) if r.width() > 0]
            if key not in self.stacks or not rects:
                continue
            c = self.color(window, key)
            active = key == active_key  # the stack you are on: brighter, thicker — unmistakable
            box = functools.reduce(QRect.united, rects)
            path = rounded(QRectF(box).adjusted(1, 2, -1, -1), 6)
            fill = QColor(c)
            fill.setAlphaF(0.32 if active else 0.10)
            p.fillPath(path, fill)
            p.setPen(QPen(c, 3.0 if active else 1.6))
            p.drawPath(path)
            # a small arrow at the stack's right end: ◂ folds it, ▸ fans it out (as Vivaldi's)
            opened = self.stacks[key]['open']
            last = rects[-1]
            right = last.right() - (20 if CONF['closebuttons'] else 0)  # left of the tab's close button
            handle = QRect(right - 15, last.top() + 4, 13, last.height() - 7)
            p.fillPath(rounded(handle, 4), c)
            p.setPen(contrast(c))
            p.drawText(handle, Qt.AlignCenter, '◂' if opened else '▸')
            hits[key] = handle
            if not opened:  # folded: the count in a pill, left of the arrow
                label = str(len(ms))
                width = max(16, QFontMetrics(self.font).horizontalAdvance(label) + 10)
                pill = QRect(handle.left() - 5 - width, last.center().y() - 8, width, 16)
                p.fillPath(rounded(pill, 4), c)
                p.drawText(pill, Qt.AlignCenter, label)
                hits[key] = handle.united(pill)
                icon = w['icons'].get(key)  # the borrowed favicon, in the slot Falkon leaves empty
                if icon is not None and not icon.isNull():
                    p.drawPixmap(QRect(last.left() + 6, last.center().y() - 8, 16, 16), icon.pixmap(16, 16))
                self.draw_label(p, helper, last, pill.left() - 6, w['labels'].get(key, ''))
                p.setFont(self.font)
        w['hits'] = hits
        if alive(target) and target.browserWindow() is window:
            hl = window.palette().highlight().color()
            path = rounded(QRectF(rect(target)).adjusted(1, 2, -1, -1), 6)
            fill = QColor(hl)
            fill.setAlphaF(0.25)
            p.fillPath(path, fill)
            p.setPen(QPen(hl, 2))
            p.drawPath(path)
        sel = [t for t in w['selected'] if alive(t) and t.browserWindow() is window]
        if sel:  # the selection: dashed, as Vivaldi's
            pen = QPen(window.palette().highlight().color(), 1.6, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            for t in sel:
                r = rect(t)
                if r.width() > 0:
                    p.drawPath(rounded(QRectF(r).adjusted(2, 3, -2, -2), 5))
        own = w['own']
        if own and own['active']:  # a folded stack on the move: where it will land, and the stack
            c = self.color(window, own['key']) if own['key'] in self.stacks else window.palette().highlight().color()
            x = own['gap_x']
            p.fillRect(QRect(x - 1, 3, 3, helper.height() - 6), c)
            ghost = QRect(own['pos'].x() - own['grab'], 2, own['width'], helper.height() - 4)
            fill = QColor(c)
            fill.setAlphaF(0.30)
            p.fillPath(rounded(ghost, 6), fill)
            p.setPen(QPen(c, 1.6))
            p.drawPath(rounded(ghost, 6))

    def draw_label(self, p, helper, tab, limit, text):
        """A folded stack's name, centred on the tab like the other titles, kept clear of the
        favicon on the left and the pill on the right (elided when too long)."""
        if not text:
            return
        fm = QFontMetrics(helper.font())
        left = tab.left() + 30
        room = limit - left
        if room <= 8:
            return
        text = fm.elidedText(text, Qt.ElideRight, room)
        width = fm.horizontalAdvance(text)
        x = min(max(tab.center().x() - width // 2, left), limit - width)
        p.setFont(helper.font())
        p.setPen(helper.palette().color(QPalette.WindowText))
        p.drawText(QRect(x, tab.top(), width + 2, tab.height()), Qt.AlignVCenter | Qt.AlignLeft, text)

    # --- the tab bar's events ---
    @guard
    def on_event(self, window, helper, ev):
        w = self.windows.get(window)
        if not w:
            return False
        t = ev.type()
        tw = window.tabWidget()
        off = tw.pinnedTabsCount()
        if t == QEvent.Resize:
            w['overlay'].setGeometry(helper.rect())
        elif t == QEvent.ChildPolished:
            child = ev.child()
            if not CONF['closebuttons'] and child.metaObject().className() == 'CloseButton':
                mute(child, True)
        elif t == QEvent.ContextMenu:
            i = helper.tabAt(ev.pos())
            if i < 0 or tw.tabBar().isDragInProgress():
                return False
            tab, at = tw.webTab(i + off), ev.globalPos()
            QTimer.singleShot(0, lambda: self.show_menu(window, tab, at))
            return True
        elif t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            pos = ev.position().toPoint()
            for key, r in w['hits'].items():
                if r.contains(pos):
                    self.toggle(window, key)
                    return True
            i = helper.tabAt(pos)
            if i < 0:
                return False
            tab = tw.webTab(i + off)
            mods = ev.modifiers()
            if mods & (Qt.ControlModifier | Qt.ShiftModifier):
                self.select(window, tab, range_=bool(mods & Qt.ShiftModifier))
                w['eat_release'] = True
                return True
            self.clear_selection(window)
            w['anchor'] = tab
            r = helper.tabRect(i)
            d = {'tab': tab, 'start': pos, 'pos': pos, 'active': False,
                 'grab': pos.x() - r.left(), 'width': r.width()}
            st = self.stacks.get(sid(tab))
            if st and not st['open']:  # a folded stack: our own drag, Qt's cannot pass hidden tabs
                w['own'] = dict(d, key=sid(tab), gap_x=r.left(), before=None)
                return True
            w['drag'] = d
        elif t == QEvent.MouseMove and ev.buttons() & Qt.LeftButton:
            pos = ev.position().toPoint()
            if w['own']:
                self.own_move(window, pos)
                return True
            if w['drag']:
                self.drag_move(window, pos)
        elif t == QEvent.MouseButtonRelease:
            if w['eat_release']:
                w['eat_release'] = False
                return True
            if w['own']:
                own, w['own'] = w['own'], None
                QTimer.singleShot(0, lambda: self.own_drop(window, own))
                return True
            if w['drag']:
                d, w['drag'] = w['drag'], None
                w['watchdog'].stop()
                QTimer.singleShot(0, lambda: self.drop(window, d))
        return False  # Falkon keeps its own drag: tabs slide freely

    # Falkon's drag of a plain tab, watched: held over part of another tab, it stacks there
    def drag_move(self, window, pos):
        w = self.windows[window]
        d = w['drag']
        if not d['active']:
            if (pos - d['start']).manhattanLength() < QApplication.startDragDistance():
                return
            d['active'] = True
            w['watchdog'].start()
        d['pos'] = pos
        under = self.under(window, d)
        if under is not w['cand']:  # the timer runs while the tab stays over the same one
            self.disarm(window)
            w['cand'] = under
            if under is not None:
                w['hold'].start(DELAY)

    def under(self, window, d):
        """The tab the dragged one covers most (a fifth of it at least), else None. The dragged
        tab follows the mouse: its left edge is the mouse minus where it was grabbed."""
        w, tw = self.windows[window], window.tabWidget()
        helper, pos = w['helper'], d['pos']
        if not -16 <= pos.y() <= helper.height() + 16:
            return None
        left = pos.x() - d['grab']
        right = left + d['width']
        off = tw.pinnedTabsCount()
        best, most = None, 0.2
        for j in range(helper.count()):
            t = tw.webTab(j + off)
            if not helper.isTabVisible(j) or t is d['tab']:
                continue
            r = helper.tabRect(j)
            cover = (min(r.right(), right) - max(r.left(), left)) / max(1, r.width())
            if cover > most:
                best, most = t, cover
        return best

    @guard
    def arm(self, window):
        w = self.windows.get(window)
        if w and w['drag'] and w['drag']['active'] and w['cand'] is not None:
            w['target'] = w['cand']
            w['overlay'].update()

    def disarm(self, window):
        w = self.windows[window]
        w['hold'].stop()
        if w['target'] is not None:
            w['target'] = None
            w['overlay'].update()

    @guard
    def check_drag(self, window):
        w = self.windows.get(window)
        if w and w['drag'] and not QApplication.mouseButtons() & Qt.LeftButton:
            self.finish(window)

    def finish(self, window):
        """End a drag whose release we did not see (Falkon's drag out of the window)."""
        w = self.windows.get(window)
        if w and w['drag']:
            log('drag ended without a release seen')
            d, w['drag'] = w['drag'], None
            w['watchdog'].stop()
            QTimer.singleShot(0, lambda: self.drop(window, d))

    @guard
    def drop(self, window, d):
        """After Falkon's own move: stack on the lit tab, or fix the stacks around the move
        (put down between two tabs of an open stack, it joins it)."""
        w = self.windows.get(window)
        if not w:
            return
        target, w['cand'] = w['target'], None
        self.disarm(window)
        tab = d['tab']
        if not alive(tab) or tab.browserWindow() is not window:
            self.apply(window)
            return
        if not d['active']:  # a plain click: now a folded stack may open by itself
            self.current_changed(window)
            return
        if alive(target) and target.browserWindow() is window:
            self.stack_with(window, [tab], target)
            return
        if not sid(tab):
            tw, i = window.tabWidget(), tab.tabIndex()
            s = sid(tab_at(tw, i - 1))
            if s and s == sid(tab_at(tw, i + 1)) and self.stacks.get(s, {}).get('open'):
                self.join(tab, s)
        self.apply(window)

    # our own drag of a folded stack: it lands in a gap between stacks and tabs, never inside one
    def units(self, window):
        """The bar's visible blocks as (first tab, x of its left edge); a stack is one block."""
        w, tw = self.windows[window], window.tabWidget()
        helper, off, g = w['helper'], tw.pinnedTabsCount(), self.groups(window)
        out, prev = [], None
        for j in range(helper.count()):
            if not helper.isTabVisible(j):
                continue
            t = tw.webTab(j + off)
            s = sid(t)
            if s and s == prev:
                continue
            prev = s
            out.append((g[s][0] if s else t, helper.tabRect(j).left()))
        return out

    def own_move(self, window, pos):
        w = self.windows[window]
        own = w['own']
        if not own['active']:
            if (pos - own['start']).manhattanLength() < QApplication.startDragDistance():
                return
            own['active'] = True
        own['pos'] = pos
        h = w['helper']
        units = [u for u in self.units(window) if sid(u[0]) != own['key']]
        right = max((h.tabRect(j).right() for j in range(h.count()) if h.isTabVisible(j)), default=0)
        gaps = units + [(None, right + 1)]
        mid = pos.x() - own['grab'] + own['width'] / 2
        own['before'], own['gap_x'] = min(gaps, key=lambda g: abs(g[1] - mid))
        w['overlay'].update()

    @guard
    def own_drop(self, window, own):
        w = self.windows.get(window)
        if not w:
            return
        w['overlay'].update()
        tab = own['tab']
        if not alive(tab):
            return
        if not own['active']:  # a plain click on a folded stack: select it (it may open)
            window.tabWidget().setCurrentIndex(tab.tabIndex())
            self.current_changed(window)
            return
        before = own['before']
        ms = self.members(window, own['key'])
        if ms and before not in ms:
            self.move_tabs(window, ms, before)
        self.apply(window)

    # --- settings ---
    def showSettings(self, parent):
        d = QDialog(parent)
        d.finished.connect(d.deleteLater)  # freed once closed and read
        d.setWindowTitle('Tab stacks')
        form = QFormLayout(d)
        boxes = {}
        for key, label in (('autoopen', 'Open a stack by itself when one of its tabs is active'),
                           ('autofold', 'Fold the other stacks when you switch tabs (more room for the active one)'),
                           ('closebuttons', 'Close buttons on tabs (else middle click, or x in Vim)')):
            boxes[key] = QCheckBox(label)
            boxes[key].setChecked(bool(CONF[key]))
            form.addRow('', boxes[key])
        width = QSpinBox()
        width.setRange(100, 300)
        width.setSuffix(' px')
        width.setValue(CONF['tabwidth'])
        form.addRow('Tab width when the bar is crowded (names need ~180)', width)
        # tags: they live here even with no tab open; every change applies at once
        self.cats_list = QListWidget()
        self.cats_refresh()
        form.addRow('Tags', self.cats_list)
        row = QHBoxLayout()
        for label, fn in (('New…', lambda: self.cat_new(d)),
                          ('Edit…', lambda: self.cat_pick(d, self.cat_edit)),
                          ('Patterns…', lambda: self.cat_pick(d, self.cat_patterns)),
                          ('Up', lambda: self.cat_move(-1)),
                          ('Down', lambda: self.cat_move(1)),
                          ('Delete…', lambda: self.cat_pick(d, self.cat_delete))):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        form.addRow('', row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec() != QDialog.Accepted:
            return
        for k, b in boxes.items():
            CONF[k] = int(b.isChecked())
        CONF['tabwidth'] = width.value()
        for k, v in CONF.items():
            self.settings.setValue('TabStack/' + k, v)
        self.set_tab_width()
        for window, w in self.windows.items():
            self.close_buttons(w, CONF['closebuttons'])
            self.later(window)


def command(name):
    if PLUGIN:
        PLUGIN.command(name)


Falkon.registerPlugin(TabStack())
