# Redirect: sites open elsewhere before any request leaves, as Vivaldi's Redirector did, by
# rules of one line each: "youtube.com youtu.be = https://yewtu.be" (a host covers its
# subdomains; path and query kept; a line starting with # is off). YouTube's own links are
# translated for Invidious, and its embeds inside other pages go too. Falkon asks the
# interceptor about every request, so the test is a host lookup first.
# Rules: Preferences > Extensions > Redirect > Settings (extensions.ini).
import os

import Falkon
from PySide6 import QtCore
from PySide6.QtCore import QSettings, QUrl, QUrlQuery
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout

YOUTUBE = ('youtube.com', 'youtu.be', 'youtube-nocookie.com')
DEFAULT = ' '.join(YOUTUBE) + ' = https://yewtu.be'  # a public instance: set your own
CONF = {'text': DEFAULT, 'rules': {}}  # the rules' text; host -> site
Type = QWebEngineUrlRequestInfo.ResourceType
ENCODED = QUrl.ComponentFormattingOption.FullyEncoded


def full(url):
    """A site's address with its scheme, no "/" at the end: "tube.example.org" works too."""
    return (url if '://' in url else 'https://' + url).rstrip('/')


def parse(text):
    """Host -> site, from the lines "host host = site"."""
    rules = {}
    for line in text.splitlines():
        hosts, eq, site = line.partition('=')
        if eq and site.strip() and not line.lstrip().startswith('#'):
            for host in hosts.lower().split():
                rules[host] = full(site.strip())
    return rules


def rule(host):
    """The rule's host for this host (itself or a parent), else None."""
    while host and host not in CONF['rules']:
        host = host.partition('.')[2]
    return host or None


def target(url, main):
    """The new URL for a page (and for a YouTube embed inside another page), else None."""
    key = rule(url.host())
    if key is None:
        return None
    tube = key in YOUTUBE
    host, path, query = url.host(), url.path(), url.query(ENCODED)
    if not main and not (tube and path.startswith('/embed/')):
        return None
    if tube and host == 'youtu.be':  # share links: youtu.be/ID?t=35
        path, query = '/watch', 'v=' + path.strip('/') + ('&' + query if query else '')
    elif tube and path == '/results':  # YouTube search
        path, query = '/search', 'q=' + QUrlQuery(url).queryItemValue('search_query', ENCODED)
    out = QUrl(CONF['rules'][key] + path)
    if query:
        out.setQuery(query)
    return out


def load(text):
    CONF['text'], CONF['rules'] = text, parse(text)


class Interceptor(Falkon.UrlInterceptor):
    def interceptRequest(self, info):
        kind = info.resourceType()
        if kind in (Type.ResourceTypeMainFrame, Type.ResourceTypeSubFrame):
            out = target(info.requestUrl(), kind == Type.ResourceTypeMainFrame)
            if out is not None:
                info.redirect(out)


class Redirect(Falkon.PluginInterface, QtCore.QObject):
    # Falkon makes this object without QObject's __init__: lambdas only, never bound methods.
    def init(self, state, settingsPath):
        self.settings = QSettings(os.path.join(settingsPath, 'extensions.ini'), QSettings.IniFormat)
        old = self.settings.value('Redirect/instance')  # before the rules: the Invidious instance alone
        load(str(self.settings.value('Redirect/rules', ' '.join(YOUTUBE) + ' = ' + full(str(old)) if old else DEFAULT)))
        self.interceptor = Interceptor()
        Falkon.MainApplication.instance().networkManager().installUrlInterceptor(self.interceptor)
        # gone before Python stops: Qt calling into a stopped Python crashes Falkon
        self.quit = lambda: self.unload()
        QApplication.instance().aboutToQuit.connect(self.quit)

    def unload(self):
        if self.interceptor is None:
            return
        try:
            QApplication.instance().aboutToQuit.disconnect(self.quit)
        except (RuntimeError, TypeError):
            pass
        Falkon.MainApplication.instance().networkManager().removeUrlInterceptor(self.interceptor)
        self.interceptor = None

    def showSettings(self, parent):
        d = QDialog(parent)
        d.finished.connect(d.deleteLater)  # freed once closed and read
        d.setWindowTitle('Redirect')
        box = QVBoxLayout(d)
        box.addWidget(QLabel('One line each: sites = where they open. A line starting with # is off.'))
        rules = QPlainTextEdit(CONF['text'])
        rules.setMinimumSize(480, 160)
        rules.setPlaceholderText(DEFAULT)
        box.addWidget(rules)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        box.addWidget(buttons)
        if d.exec() == QDialog.Accepted:
            load(rules.toPlainText().strip())
            self.settings.setValue('Redirect/rules', CONF['text'])

    def testPlugin(self):
        return True


Falkon.registerPlugin(Redirect())
