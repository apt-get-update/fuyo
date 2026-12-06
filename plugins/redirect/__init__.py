# Redirect: YouTube pages and embeds open on your Invidious before any request leaves, as
# Vivaldi's Redirector did. Falkon asks the interceptor about every request, so the test is a
# host lookup first. Instance: Preferences > Extensions > Redirect > Settings (extensions.ini).
import os

import Falkon
from PySide6 import QtCore
from PySide6.QtCore import QSettings, QUrl, QUrlQuery
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFormLayout, QLineEdit

CONF = {'instance': 'https://yewtu.be'}  # a public instance: set your own in its settings


def full(url):
    """An instance address with its scheme: "tube.example.org" works too."""
    return url if '://' in url else 'https://' + url
Type = QWebEngineUrlRequestInfo.ResourceType
ENCODED = QUrl.ComponentFormattingOption.FullyEncoded


def youtube(host):
    return host in ('youtube.com', 'youtu.be', 'youtube-nocookie.com', 'www.youtube-nocookie.com') \
        or host.endswith('.youtube.com')


def target(url, main):
    """Invidious URL for a YouTube page (embeds also inside other pages), else None."""
    host, path, query = url.host(), url.path(), url.query(ENCODED)
    if not main and not path.startswith('/embed/'):
        return None
    if host == 'youtu.be':  # share links: youtu.be/ID?t=35
        path, query = '/watch', 'v=' + path.strip('/') + ('&' + query if query else '')
    elif path == '/results':  # YouTube search
        path, query = '/search', 'q=' + QUrlQuery(url).queryItemValue('search_query', ENCODED)
    out = QUrl(CONF['instance'].rstrip('/') + path)
    if query:
        out.setQuery(query)
    return out


class Interceptor(Falkon.UrlInterceptor):
    def interceptRequest(self, info):
        url, kind = info.requestUrl(), info.resourceType()
        if youtube(url.host()) and kind in (Type.ResourceTypeMainFrame, Type.ResourceTypeSubFrame):
            out = target(url, kind == Type.ResourceTypeMainFrame)
            if out is not None:
                info.redirect(out)


class Redirect(Falkon.PluginInterface, QtCore.QObject):
    # Falkon makes this object without QObject's __init__: lambdas only, never bound methods.
    def init(self, state, settingsPath):
        self.settings = QSettings(os.path.join(settingsPath, 'extensions.ini'), QSettings.IniFormat)
        CONF['instance'] = full(str(self.settings.value('Redirect/instance', CONF['instance'])))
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
        form = QFormLayout(d)
        instance = QLineEdit(CONF['instance'])
        instance.setMinimumWidth(320)
        instance.setPlaceholderText('https://…')
        form.addRow('Invidious:', instance)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec() == QDialog.Accepted and instance.text().strip():
            CONF['instance'] = full(instance.text().strip())
            self.settings.setValue('Redirect/instance', CONF['instance'])

    def testPlugin(self):
        return True


Falkon.registerPlugin(Redirect())
