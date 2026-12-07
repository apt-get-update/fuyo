# Start page: Falkon's own Speed Dial, Vivaldi-style, at extension://startpage/ (page.html).
# Folders are tiles showing their dials' previews; click one to open it.
# Drag a dial: between tiles to reorder, onto a folder to file it, onto another dial to make a
# folder of both, onto « ‹ Speed Dial » to take it out of its folder. Right-click (Falkon's own
# menu) a dial to edit its name and URL, refresh its preview (loaded off screen in your profile) or remove it (a dial also gets a new preview each time it loads in a tab); a folder to rename or
# ungroup it.
# Storage: the bookmarks' "Speed Dial" folder (Bookmarks Menu), as Vivaldi keeps it: its order
# is the dials', its subfolders theirs (one level), so they are kept, edited, imported and
# exported with the bookmarks. Falkon's own Speed Dial mirrors its addresses, so its « Add to
# Speed Dial » button adds to the folder (new dials at the end) and its remove takes them out.
# Before the folder: "[Folder] Name" titles in Falkon's Speed Dial and the top-level order in
# startpage.json (next to extensions.ini), moved in once and left as they were.
# Look: ~/.local/share/startpage/{colors.css,wallpaper.jpg}, kept by Noctalia (templates/startpage).
# Tile size: Preferences > Extensions > Speed Dial > Settings.
import base64
import html
import json
import os
import re
import time

import Falkon
from PySide6 import QtCore
from PySide6.QtCore import QObject, Slot, QSettings, QBuffer, QByteArray, QCryptographicHash, QIODevice, QMetaObject, Q_ARG, Qt, QTimer, QUrl, QUrlQuery
from PySide6.QtGui import QIcon, QImage
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineUrlRequestJob
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFormLayout, QInputDialog, QLabel, QLineEdit, QSpinBox

LOOK = os.path.expanduser('~/.local/share/startpage')
FAVICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'favicon.svg')
PAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'page.html')
CONF = {'tile': 19}  # widest tile in rem (a folder's tile shows 3 × 3 previews; a new tab gets an empty, focused bar)


def speed_dial():
    """Falkon's SpeedDial object (not wrapped for Python: reached through its slots)."""
    for child in Falkon.MainApplication.instance().plugins().children():
        if child.metaObject().className() == 'SpeedDial':
            return child
    return None


MARK = '\u2063'  # invisible: "[Folder] Name" titles we wrote, not a page called "[PATCH] foo"


def split(title, known=()):
    """(folder, name) of a dial's title. Titles from before MARK count when the folder is known."""
    marked = title.startswith(MARK + '[')
    if (marked or title.startswith('[')) and ']' in title:
        folder, name = title[len(MARK) if marked else 0:][1:].split(']', 1)
        if marked or 'f:' + folder.strip() in known:
            return folder.strip(), name.strip()
    return '', title


def falkon_thumb(url):
    md4 = QCryptographicHash.hash(QByteArray(url.encode()), QCryptographicHash.Md4).toHex().data().decode()
    return os.path.join(Falkon.DataPaths.currentProfilePath(), 'thumbnails', md4 + '.png')


_asked = set()
DIALS = set()  # the dials' URLs (no trailing /), as the start page last listed them
OPENING = ['', 0.0]  # the dial just clicked on the start page, and when: its tab may land elsewhere (redirect, sign-in)


def dial_icon(url):
    """The dial's icon, as its tab last showed it (next to Falkon's preview)."""
    return falkon_thumb(url)[:-4] + '-icon.png'


def dial_for(url):
    """The dial this URL opens, else ''."""
    u = url.rstrip('/')
    return next((d for d in DIALS if d.rstrip('/') == u), '')


def thumb_path(url):
    """Falkon's preview, else None, and Falkon is asked to render it (once a session)."""
    path = falkon_thumb(url)
    if os.path.exists(path):
        return path
    if url not in _asked:
        _asked.add(url)
        render(url)
    return None


QUEUE, BUSY, AFTER = [], [], {}  # dials waiting for a preview; the one loading off screen; what to do once it is saved


def render(url, then=None):
    """Load the dial off screen in Falkon's own profile (your session and cookies, so your sites' dark
    mode, signed in), muted, and save its picture as the preview. One at a time. Falkon's own preview
    page has none of that: a fresh profile, light, signed out."""
    if url not in QUEUE and not any(u == url for u, _ in BUSY):
        QUEUE.append(url)
    if then:
        AFTER[url] = then
    if not BUSY:
        render_next()


def render_next():
    if not QUEUE:
        return
    url = QUEUE.pop(0)
    view = QWebEngineView()
    view.setPage(QWebEnginePage(Falkon.MainApplication.instance().webProfile(), view))
    view.page().setAudioMuted(True)
    view.setAttribute(Qt.WA_DontShowOnScreen)  # drawn, never on screen
    view.resize(1280, 720)
    view.show()
    BUSY[:] = [(url, view)]
    settle, give_up = QTimer(view), QTimer(view)  # owned by the view: gone with it
    settle.setSingleShot(True)
    give_up.setSingleShot(True)

    def done():
        if not BUSY or BUSY[0][1] is not view:
            return
        BUSY.clear()
        snap(view, url)
        view.deleteLater()
        try:
            AFTER.pop(url, lambda: None)()
        except RuntimeError:  # the start page it would redraw is closed
            pass
        render_next()

    settle.timeout.connect(done)
    give_up.timeout.connect(done)
    view.loadFinished.connect(lambda ok: settle.start(2000))  # redirects restart the wait
    give_up.start(30000)
    view.load(QUrl(url))


def stop_rendering():
    """At quit: no timer may call into Python once it has stopped."""
    QUEUE.clear()
    AFTER.clear()
    for _, view in BUSY:
        for t in view.findChildren(QTimer):
            t.stop()
        view.deleteLater()
    BUSY.clear()


SD_TITLE = 'Speed Dial'


def bookmarks():
    return Falkon.MainApplication.instance().bookmarks()


def new_item(kind, title, url=''):
    item = Falkon.BookmarkItem(kind)
    item.setTitle(title)
    if url:
        item.setUrl(QUrl(url))
    KEEP.append(item)  # made here, owned by the bookmarks' tree: Python must never free it
    return item


KEEP = []


class Store:
    """Dials as [url, folder, name] in the folder's order, plus the top-level order."""

    def __init__(self, path):
        self.path = path
        self.mirrored = None  # the addresses last written to Falkon's Speed Dial

    def folder(self):
        for item in bookmarks().menuFolder().children():
            if item.isFolder() and item.title() == SD_TITLE:
                return item
        return self.migrate()

    def old_dials(self):
        """Falkon's Speed Dial as it was: [url, folder, name], and startpage.json's order."""
        try:
            with open(self.path, encoding='utf-8') as f:
                known = json.load(f).get('top', [])
        except (OSError, ValueError):
            known = []
        sd = speed_dial()
        if sd:
            QMetaObject.invokeMethod(sd, 'saveSettings', Qt.DirectConnection)
        raw = Falkon.Settings().value('SpeedDial/pages', '') or ''
        out = []
        for entry in raw.split('";'):
            if '"|' in entry:
                url, title = entry.split('"|', 1)
                out.append([url[5:], *split(html.unescape(title[7:]), known)])
        return out, known

    def migrate(self):
        sd = new_item(Falkon.BookmarkItem.Folder, SD_TITLE)
        bookmarks().addBookmark(bookmarks().menuFolder(), sd)
        dials, known = self.old_dials()
        keys = [k for k in known]
        for u, f, _ in dials:
            k = 'f:' + f if f else 'u:' + u
            if k not in keys:
                keys.append(k)
        for k in keys:
            if k.startswith('f:'):
                inner = [d for d in dials if d[1] == k[2:]]
                if inner:
                    folder = new_item(Falkon.BookmarkItem.Folder, k[2:])
                    bookmarks().addBookmark(sd, folder)
                    for u, _, n in inner:
                        bookmarks().addBookmark(folder, new_item(Falkon.BookmarkItem.Url, n, u))
            else:
                d = next((d for d in dials if d[0] == k[2:] and not d[1]), None)
                if d:
                    bookmarks().addBookmark(sd, new_item(Falkon.BookmarkItem.Url, d[2], d[0]))
        return sd

    def dials(self):
        out = []
        for item in self.folder().children():
            if item.isUrl():
                out.append([item.url().toString(), '', item.title()])
            elif item.isFolder():
                out += [[d.url().toString(), item.title(), d.title()] for d in item.children() if d.isUrl()]
        DIALS.clear()
        DIALS.update(d[0] for d in out)
        return out

    def top(self, dials):
        """Top-level keys in order: 'f:Folder' and 'u:url' of unfiled dials."""
        keys = []
        for url, folder, _ in dials:
            k = 'f:' + folder if folder else 'u:' + url
            if k not in keys:
                keys.append(k)
        return keys

    def save(self, dials, top):
        """The folder made to match: items moved (kept, with what the bookmarks know of them),
        new ones added, the ones gone removed."""
        for k in list(top):  # a folder left with one dial goes; that one comes out in its place
            inner = [d for d in dials if k.startswith('f:') and d[1] == k[2:]]
            if len(inner) == 1:
                inner[0][1] = ''
                top[top.index(k)] = 'u:' + inner[0][0]
        b, sd = bookmarks(), self.folder()
        items, folders = {}, {}
        for item in list(sd.children()):
            if item.isUrl():
                items.setdefault(item.url().toString(), item)
            elif item.isFolder():
                folders.setdefault(item.title(), item)
                for d in list(item.children()):
                    if d.isUrl():
                        items.setdefault(d.url().toString(), d)

        def put(item, parent, row, title):
            if item.title() != title:
                item.setTitle(title)
                b.changeBookmark(item)
            if item.parent() is not None and item.parent() == parent and parent.children().index(item) == row:
                return
            if item.parent() is not None:
                b.removeBookmark(item)
            b.insertBookmark(parent, row, item)

        row = 0
        for k in top:
            if k.startswith('f:'):
                inner = [d for d in dials if d[1] == k[2:]]
                if not inner:
                    continue
                folder = folders.pop(k[2:], None) or new_item(Falkon.BookmarkItem.Folder, k[2:])
                put(folder, sd, row, k[2:])
                row += 1
                for r, (u, _, n) in enumerate(inner):
                    put(items.pop(u, None) or new_item(Falkon.BookmarkItem.Url, n, u), folder, r, n)
            else:
                d = next((d for d in dials if d[0] == k[2:] and not d[1]), None)
                if d:
                    put(items.pop(d[0], None) or new_item(Falkon.BookmarkItem.Url, d[2], d[0]), sd, row, d[2])
                    row += 1
        for item in list(items.values()) + [f for f in folders.values() if not f.children()]:
            b.removeBookmark(item)
        self.mirror([d[0] for d in dials])

    def mirror(self, urls):
        """Falkon's own Speed Dial: the folder's addresses (its button then knows a dial)."""
        sd = speed_dial()
        if sd is None or urls == self.mirrored:
            return
        self.mirrored = list(urls)
        names = {d[0]: d[2] for d in self.dials()}
        raw = ''.join('url:"%s"|title:"%s";' % (u.replace('"', '').replace("'", ''),
                      names.get(u, u).replace('"', '&quot;').replace("'", '&apos;')) for u in urls)
        QMetaObject.invokeMethod(sd, 'changed', Qt.DirectConnection, Q_ARG(str, raw))
        QMetaObject.invokeMethod(sd, 'saveSettings', Qt.DirectConnection)

    def falkon_changed(self):
        """Falkon's Speed Dial changed (its button): a new address goes at the folder's end, one
        gone leaves it."""
        theirs = [u for u, _, _ in self.old_dials()[0]]
        if theirs == self.mirrored:
            return
        dials = self.dials()
        ours = [d[0] for d in dials]
        names = {u: n for u, _, n in self.old_dials()[0]}
        dials = [d for d in dials if d[0] in theirs] + [[u, '', names.get(u, u)] for u in theirs if u not in ours]
        self.mirrored = theirs
        self.save(dials, self.top(dials))

    def state(self):
        dials = self.dials()
        tile = lambda u, n: {'url': u, 'name': n, 'img': small_thumb(thumb_path(u)),
                             'busy': u in QUEUE or any(u == b for b, _ in BUSY)}  # a new preview on the way
        items = []
        for k in self.top(dials):
            if k.startswith('f:'):
                items.append({'folder': k[2:], 'tiles': [tile(u, n) for u, f, n in dials if f == k[2:]]})
            else:
                items.append(next(tile(u, n) for u, f, n in dials if u == k[2:] and not f))
        return items


_files = {}


def cached(path):
    """File bytes, kept in memory until the file changes (the page loads many small images)."""
    try:
        mtime = os.path.getmtime(path)
    except (OSError, TypeError):
        return b''
    hit = _files.get(path)
    if not hit or hit[0] != mtime:
        hit = _files[path] = (mtime, open(path, 'rb').read())
    return hit[1]


_small = {}


def small_thumb(path):
    """Preview as a small JPEG data URI, inlined in the page so it paints complete at once."""
    if not path:
        return ''
    mtime = os.path.getmtime(path)
    hit = _small.get(path)
    if not hit or hit[0] != mtime:
        img = QImage(path)
        if img.width() > 480:
            img = img.scaledToWidth(480, Qt.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, 'JPEG', 82)
        hit = _small[path] = (mtime, 'data:image/jpeg;base64,' + base64.b64encode(buf.data().data()).decode())
    return hit[1]


def data_uri(path, mime):
    return 'data:%s;base64,%s' % (mime, base64.b64encode(cached(path)).decode())


def place(seq, item, before):
    """Put item in seq before `before` (or at the end)."""
    if item in seq:
        seq.remove(item)
    seq.insert(seq.index(before) if before in seq else len(seq), item)


def foreign(job):
    """A request made by a web site (not this extension's page, not the address bar)."""
    origin = job.initiator()
    return not origin.isEmpty() and origin.scheme() != 'extension'


class Handler(Falkon.ExtensionSchemeHandler):
    def __init__(self, store):
        super().__init__()
        self.store = store

    def requestStarted(self, job):
        url = job.requestUrl()
        q = QUrlQuery(url)
        arg = lambda k: q.queryItemValue(k, QUrl.ComponentFormattingOption.FullyDecoded)
        path = url.path()
        if foreign(job):  # a web site asking for icons or thumbnails would learn your history
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
        elif path == '/thumb':
            self.file(job, thumb_path(arg('url')), b'image/png')
        elif path == '/favicon':  # the tab icon: favicon.svg (empty tiles in a frame) in Noctalia's colours
            svg = cached(FAVICON).decode()
            css = dict(re.findall(r'--([\w-]+):\s*(#[0-9a-fA-F]+)', cached(os.path.join(LOOK, 'colors.css')).decode()))
            for var, colour in (('surface', '#2a2620'), ('fg-dim', '#b5aea3'), ('primary', '#e8dcc4')):
                svg = svg.replace(colour, css.get(var, colour))
            self.setReply(job, b'image/svg+xml', svg.encode())
        elif path == '/icon':  # favicon: Falkon's for the page or its site (none: the page drops it)
            if os.path.exists(dial_icon(arg('url'))):
                return self.file(job, dial_icon(arg('url')), b'image/png')
            site = QUrl(arg('url'))
            img = Falkon.IconProvider.imageForUrl(site, True)
            if img.isNull():
                img = Falkon.IconProvider.imageForDomain(site, True)
            if img.isNull():  # caf.fr known as www.caf.fr, or the other way round
                other = QUrl(site)
                host = site.host()
                other.setHost(host[4:] if host.startswith('www.') else 'www.' + host)
                img = Falkon.IconProvider.imageForDomain(other, True)
            if img.isNull():
                self.setReply(job, b'image/png', b'')
                return
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            img.save(buf, 'PNG')
            self.setReply(job, b'image/png', buf.data().data())
        else:  # the page, with its state in it (edits come through Bridge, not URLs)
            state = self.state_json().replace('</', '<\\/')
            with open(PAGE, encoding='utf-8') as f:
                page = f.read().replace('/*STATE*/null', state)
            page = page.replace('minmax(15rem, 19rem)', 'minmax(%.2frem, %drem)' % (CONF['tile'] * 15 / 19, CONF['tile']))
            # colours and wallpaper inline too: the first paint is the finished page
            page = page.replace('<link rel="stylesheet" href="colors.css">',
                                '<style>%s</style>' % cached(os.path.join(LOOK, 'colors.css')).decode())
            page = page.replace('url("wallpaper")', 'url("%s")' % data_uri(os.path.join(LOOK, 'wallpaper.jpg'), 'image/jpeg'))
            self.setReply(job, b'text/html', page.encode())

    def state_json(self, error=''):
        return json.dumps({'items': self.store.state(), 'error': error})

    def file(self, job, path, mime):
        self.setReply(job, mime, cached(path))

    def api(self, op, arg):
        s = self.store
        dials = s.dials()
        top = s.top(dials)
        find = lambda url: next(d for d in dials if d[0] == url)
        if op == 'move':  # dial into folder ('' = top level), before key ('' = at the end)
            d, folder, before = find(arg('url')), arg('folder'), arg('before')
            d[1] = folder
            dials.remove(d)
            if folder:
                at = next((i for i, x in enumerate(dials) if 'u:' + x[0] == before), None)
                if at is None:
                    at = max((i + 1 for i, x in enumerate(dials) if x[1] == folder), default=len(dials))
                dials.insert(at, d)
                top = [k for k in top if k != 'u:' + d[0]]
            else:
                dials.append(d)
                place(top, 'u:' + d[0], before)
        elif op == 'movefolder':
            place(top, 'f:' + arg('name'), arg('before'))
        elif op == 'group':  # dial onto dial: a new folder of both, where the target was
            d, target = find(arg('url')), find(arg('target'))
            names = {f for _, f, _ in dials}
            name = next(n for n in ('Folder %d' % i if i else 'Folder' for i in range(99)) if n not in names)
            if 'u:' + target[0] in top:
                top[top.index('u:' + target[0])] = 'f:' + name
            top = [k for k in top if k != 'u:' + d[0]]
            target[1] = d[1] = name
            dials.remove(d)
            dials.insert(dials.index(target) + 1, d)
        elif op == 'edit':  # name and URL
            d, new = find(arg('url')), arg('newurl').strip() or arg('url')
            if new.rstrip('/') == d[0].rstrip('/'):  # only the name changed: keep the URL (and its preview)
                new = d[0]
            if new != d[0]:
                top = ['u:' + new if k == 'u:' + d[0] else k for k in top]
                d[0] = new
            d[2] = arg('name').strip() or d[2]
        elif op == 'remove':
            dials.remove(find(arg('url')))
        elif op == 'refresh':  # off screen, in your profile: the old preview stays until the new one is there
            render(arg('url'))
            return
        elif op == 'folder-rename':
            old, new = arg('old'), arg('new').strip()
            if not new or ']' in new:
                return
            for d in dials:
                if d[1] == old:
                    d[1] = new
            top = ['f:' + new if k == 'f:' + old else k for k in top]
        elif op == 'ungroup':
            name = arg('name')
            if 'f:' + name not in top:  # gone already (its last dials out)
                return
            at = top.index('f:' + name)
            top[at:at + 1] = ['u:' + u for u, f, _ in dials if f == name]
            for d in dials:
                if d[1] == name:
                    d[1] = ''
        s.save(dials, top)


class Bridge(QObject):
    """window.external.extra.startpage, in Falkon's isolated world only (web pages have no
    channel): an edit, answered with the new state."""

    def __init__(self, handler):
        super().__init__()
        self.handler = handler

    @Slot(str, str, result=str)
    def edit(self, op, args):
        if op == 'opening':  # a dial clicked: the next tab to change page takes its preview for it
            OPENING[:] = [json.loads(args).get('url', ''), time.time()]
            return ''
        error = ''
        try:
            a = json.loads(args or '{}')
            if op:
                self.handler.api(op, lambda k: str(a.get(k, '')))
        except Exception as e:  # shown on the page
            error = repr(e)
        return self.handler.state_json(error)


def page_script():
    """The page's code (the inert <script id="code"> block of page.html), for the isolated world."""
    with open(PAGE, encoding='utf-8') as f:
        code = re.search(r'<script type="text/x-startpage" id="code">(.*?)</script>', f.read(), re.S).group(1)
    script = QWebEngineScript()
    script.setName('falkon-startpage')
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setRunsOnSubFrames(False)
    script.setSourceCode('(() => {%s})();' % code)
    return script


def edit_dialog(parent, name, url):
    """Native (Kvantum) dialog for a dial's name and URL; None when cancelled."""
    d = QDialog(parent)
    d.finished.connect(d.deleteLater)  # freed once closed and read
    d.setWindowTitle('Speed Dial')
    form = QFormLayout(d)
    name_edit, url_edit = QLineEdit(name), QLineEdit(url)
    url_edit.setMinimumWidth(420)
    form.addRow('Name:', name_edit)
    form.addRow('URL:', url_edit)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)
    form.addRow(buttons)
    return (name_edit.text(), url_edit.text()) if d.exec() == QDialog.Accepted else None


def snap(view, url):
    """The tab's picture as the dial's preview, in Falkon's own format (16:9, 450 × 253)."""
    try:
        if not view.isVisible():  # a tab in the background has no picture
            return
        # the page is drawn by the GPU in a child QQuickWidget: only its framebuffer holds it
        # (grabbing the view gives an empty background)
        kids = view.findChildren(QQuickWidget)
        img = kids[0].grabFramebuffer() if kids else view.grab().toImage()
    except RuntimeError:  # the tab is closed
        return
    if img.isNull() or img.width() < 200:
        return
    dot = img.scaled(6, 6)
    if len({dot.pixel(x, y) for x in range(6) for y in range(6)}) == 1:
        return  # one flat colour: nothing drawn yet, keep the old preview
    img = img.copy(0, 0, img.width(), min(img.height(), img.width() * 9 // 16))
    img.scaled(450, 253, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).save(falkon_thumb(url), 'PNG')
    icon = view.icon()  # the tab's icon too: Falkon keeps it for the URL it landed on, not the dial's
    if not icon.isNull():
        icon.pixmap(32, 32).save(dial_icon(url), 'PNG')


class StartPage(Falkon.PluginInterface, QtCore.QObject):
    def init(self, state, settingsPath):
        self.settings = QSettings(os.path.join(settingsPath, 'extensions.ini'), QSettings.IniFormat)
        for k, v in CONF.items():
            CONF[k] = int(self.settings.value('StartPage/' + k, v))
        self.handler = Handler(Store(os.path.join(settingsPath, 'startpage.json')))
        Falkon.MainApplication.instance().networkManager().registerExtensionSchemeHandler('startpage', self.handler)
        self.bridge = Bridge(self.handler)
        store = self.handler.store
        store.mirror([d[0] for d in store.dials()])  # the folder (made now if need be) into Falkon's own
        sd = speed_dial()
        self.unhook = lambda: None
        if sd is not None:  # its « Add to Speed Dial » button: into the folder (a signal by name: not wrapped)
            sig, fn = QtCore.SIGNAL('pagesChanged()'), lambda: store.falkon_changed()
            QObject.connect(sd, sig, fn)
            self.unhook = lambda: QObject.disconnect(sd, sig, fn)
        Falkon.ExternalJsObject.registerExtraObject('startpage', self.bridge)
        self.script = page_script()
        Falkon.MainApplication.instance().webProfile().scripts().insert(self.script)
        app = Falkon.MainApplication.instance()
        self.links = []
        # lambdas, not bound methods: the plugin's QObject half is never set up, and PySide
        # crashes Falkon at random when it looks into it to connect a method
        self.conn(app.plugins().mainWindowCreated, lambda window: self.watch(window))
        self.conn(QApplication.instance().aboutToQuit, lambda: self.unload())
        for window in app.windows():
            self.watch(window)

    def watch(self, window):
        tabs = window.tabWidget()
        self.conn(tabs.tabInserted, lambda i: self.new_tab(tabs.webTab(i)))

    def new_tab(self, tab):
        """A new tab on the start page: empty address bar with the focus, ready for a search
        (Falkon does this only for its own falkon:speeddial). Once, on the tab's first load."""
        view = tab.webView()
        def ready(url=None):
            if not any(fn is ready for _, fn in self.links):
                return  # already done once
            self.links = [l for l in self.links if l[1] is not ready]
            view.urlChanged.disconnect(ready)
            if (url or view.url()).toString().startswith('extension://startpage/') and tab.isCurrentTab():
                bar = tab.locationBar()
                bar.clear()
                bar.setFocus()  # while it has the focus, Falkon does not write the URL into it
        self.conn(view.urlChanged, ready)
        if view.url().toString().startswith('extension://startpage/'):
            ready()
        self.track(view)

    def track(self, view):
        """A dial opened in a real tab: once its own page has loaded (logged in, past a sign-in page on
        another host), its preview is taken from the tab, as you see it. Falkon's own preview loads the
        page off screen, without your session, and shows the sign-in page."""
        armed = {}

        def changed(url):
            d = dial_for(url.toString())
            if not d and OPENING[0] and time.time() - OPENING[1] < 15:  # clicked, then redirected
                d, OPENING[0] = OPENING[0], ''
            if d:
                armed.update(url=d, host=QUrl(d).host(), until=time.time() + 120)

        def finished(ok):
            if not ok or not armed or time.time() > armed['until'] or view.url().host() != armed['host']:
                return  # a sign-in page on the way: wait for the dial's own host
            url = armed['url']
            armed.clear()
            QTimer.singleShot(1500, lambda: snap(view, url))  # once it has painted

        self.conn(view.urlChanged, changed)
        self.conn(view.loadFinished, finished)

    def conn(self, signal, fn):
        """Connect, and remember it: all is cut at quit, before Python stops (a Qt signal
        into a stopped Python crashes Falkon, and its session save with it)."""
        signal.connect(fn)
        self.links.append((signal, fn))

    def cut(self):
        self.unhook()
        self.unhook = lambda: None
        for signal, fn in self.links:
            try:
                signal.disconnect(fn)
            except (RuntimeError, TypeError):
                pass
        self.links = []

    def unload(self):
        if self.bridge is None:
            return
        self.cut()
        stop_rendering()
        Falkon.MainApplication.instance().webProfile().scripts().remove(self.script)
        Falkon.ExternalJsObject.unregisterExtraObject(self.bridge)
        Falkon.MainApplication.instance().networkManager().unregisterExtensionSchemeHandler(self.handler)
        self.bridge = None

    def testPlugin(self):
        return True

    def showSettings(self, parent):
        d = QDialog(parent)
        d.finished.connect(d.deleteLater)  # freed once closed and read
        d.setWindowTitle('Speed Dial')
        form = QFormLayout(d)
        tile = QSpinBox()
        tile.setRange(8, 40)
        tile.setSuffix(' rem')
        tile.setValue(CONF['tile'])
        form.addRow('Tile size:', tile)
        form.addRow('', QLabel('Applies on the next page load.'))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec() != QDialog.Accepted:
            return
        CONF.update(tile=tile.value())
        for k, v in CONF.items():
            self.settings.setValue('StartPage/' + k, v)

    def populateWebViewMenu(self, menu, view, r):
        """On the start page, Falkon's own context menu edits the dial or folder under the mouse."""
        page = view.url()
        if page.scheme() != 'extension' or page.host() != 'startpage':
            return
        link = r.linkUrl()
        icon = QIcon.fromTheme
        redraw = lambda: view.page().runJavaScript('window.startpage && startpage.refresh({})',
                                                   QWebEngineScript.ScriptWorldId.ApplicationWorld.value)
        def refresh_all(urls):  # one at a time; each tile shows it is waiting, then its new preview
            for u in urls:
                render(u, redraw)
            redraw()
        if link.isEmpty():  # the page itself: no web page menu (back, save, share…); inside a folder, its refresh
            menu.clear()
            here = page.fragment(QUrl.ComponentFormattingOption.FullyDecoded)
            if here.startswith('f='):  # not all dials at once: that would take long
                menu.addAction(icon('view-refresh'), 'Refresh previews',
                               lambda: refresh_all(d[0] for d in self.handler.store.dials() if d[1] == here[2:]))
            return
        fragment = link.fragment(QUrl.ComponentFormattingOption.FullyDecoded)
        go = lambda **args: self.go(view, page, args)
        menu.clear()
        if link.scheme() == 'extension' and fragment.startswith('f='):
            folder = fragment[2:]
            menu.addAction(icon('folder-open'), 'Open folder', lambda: view.load(link))
            menu.addSeparator()
            menu.addAction(icon('edit-rename'), 'Rename folder…', lambda: self.rename_folder(view, page, folder))
            menu.addAction(icon('object-ungroup'), 'Ungroup', lambda: go(op='ungroup', name=folder))
            menu.addAction(icon('view-refresh'), 'Refresh previews',
                           lambda: refresh_all(d[0] for d in self.handler.store.dials() if d[1] == folder))
            return
        url = link.toString().rstrip('/')
        dial = next((d for d in self.handler.store.dials() if d[0].rstrip('/') == url), None)
        if dial is None:
            return
        url = dial[0]
        menu.addAction(icon('tab-new'), 'Open in new tab', lambda: view.openUrlInNewTab(link, Falkon.Qz.NT_SelectedTab))
        menu.addSeparator()
        menu.addAction(icon('document-edit'), 'Edit…', lambda: self.edit(view, page, dial))
        menu.addAction(icon('view-refresh'), 'Refresh preview', lambda: refresh_all([url]))
        menu.addSeparator()
        menu.addAction(icon('edit-delete'), 'Remove', lambda: go(op='remove', url=url))

    def go(self, view, page, args):
        """A menu edit: done here, then the page redraws from the new state (no reload)."""
        self.handler.api(args['op'], lambda k: args.get(k, ''))
        refresh = {'poll': args.get('poll', '')}
        if page.hasFragment():
            refresh['hash'] = page.fragment(QUrl.ComponentFormattingOption.FullyEncoded)  # '50%' stays a name
        view.page().runJavaScript('window.startpage && startpage.refresh(%s)' % json.dumps(refresh),
                                  QWebEngineScript.ScriptWorldId.ApplicationWorld.value)

    def edit(self, view, page, dial):
        got = edit_dialog(view, dial[2], dial[0])
        if got:
            self.go(view, page, {'op': 'edit', 'url': dial[0], 'name': got[0], 'newurl': got[1]})

    def rename_folder(self, view, page, folder):
        name, ok = QInputDialog.getText(view, 'Folder', 'Name', QLineEdit.Normal, folder)
        if ok and name.strip() and ']' not in name:  # ']' ends the folder in a dial's title
            page.setFragment('f=' + name.strip())
            self.go(view, page, {'op': 'folder-rename', 'old': folder, 'new': name.strip()})


Falkon.registerPlugin(StartPage())
