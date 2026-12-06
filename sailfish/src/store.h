// Fuyō's data on the phone, in Falkon's own formats where Falkon has one, so the desktop and
// the phone share them: bookmarks.json (Falkon's), the history table (Falkon's browsedata.db
// schema), startpage.json (the Speed Dial: "[Folder] Name" titles, as Fuyō's startpage plugin).
// Falkon's search_engines table (same file), Falkon's settings rebuilt for the phone (fuyo.conf:
// see defaults in store.cpp). All under ~/.local/share/dragon/fuyo. Store also ties the settings
// to the web profile (user agent, cookies, downloads).
#pragma once

#include <QHash>
#include <QImage>
#include <QMutex>
#include <QObject>
#include <QPointer>
#include <QSqlDatabase>
#include <QVariantList>
#include <QWebEnginePermission>
#include <atomic>

class BookmarkItem;
class Bookmarks;
class AutoFill;
class History;
class QQmlWebChannel;
class GM_Manager;
class OpenSearchEngine;
class SiteSettingsManager;
class QNetworkAccessManager;
class QQuickWebEngineProfile;
class QQuickWebEngineDownloadRequest;

class Store : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "dragon.fuyo")
    Q_PROPERTY(QVariantMap settings READ settings NOTIFY settingsChanged)
    Q_PROPERTY(QVariantList engines READ engines NOTIFY enginesChanged)
    Q_PROPERTY(QString searchUrl READ searchUrl NOTIFY enginesChanged)
    Q_PROPERTY(QVariantList dials READ dials NOTIFY dialsChanged)
    Q_PROPERTY(QStringList dialOrder READ dialOrder NOTIFY dialsChanged)
    Q_PROPERTY(QString dataDir READ dataDir CONSTANT)
    Q_PROPERTY(QObject *webChannel READ webChannel CONSTANT) // a QQmlWebChannel
    Q_PROPERTY(QObject *greasemonkey READ greasemonkey CONSTANT) // Falkon's GM_Manager: user scripts

public:
    // dir: the data; schema: Falkon's browsedata.sql.
    Store(const QString &dir, const QString &schema, QObject *parent = nullptr);

    QString dataDir() const { return m_dir; }
    QVariantMap settings() const { return m_settings; }
    Q_INVOKABLE void set(const QString &key, const QVariant &value);
    // The last session: {urls, current (among the urls)}.
    Q_INVOKABLE QVariantMap session() const;
    Q_INVOKABLE void saveSession(const QVariantList &urls, int current);
    // The web profile, once: its user agent, cookie filter and downloads follow the settings.
    void attach(QQuickWebEngineProfile *profile);
    Q_INVOKABLE void clearSiteData(); // cookies and cache, now
    void atExit(); // as the app ends: bookmarks written, and the clear-on-exit setting's work

    // For the request interceptor (in Qt 6.8, on the GUI thread).
    struct Io {
        QString invidious;
    };
    Io io() const;

    // Search engines: Falkon's search_engines table [{name, url (%s: the words), shortcut}];
    // the default one's name in settings.engine.
    QVariantList engines() const { return m_engines; }
    QString searchUrl() const;
    Q_INVOKABLE void saveEngine(const QString &old, const QString &name, const QString &url, const QString &shortcut,
                                const QString &suggestionsUrl);
    // Suggestions for the address field's text (the suggestions signal answers), and a site's
    // own engine from its OpenSearch description (engineAdded: its name, "" when it failed).
    Q_INVOKABLE void suggest(const QString &text);
    Q_INVOKABLE void addEngineFrom(const QString &descriptionUrl);
    Q_INVOKABLE void removeEngine(const QString &name);

    // A download, when settings.downloadAsk (or askNextDownload()): the answer to downloadAsk,
    // the folder chosen ("": none, it is dropped without a word).
    Q_INVOKABLE void answerDownload(quint32 id, const QString &folder);
    Q_INVOKABLE void askNextDownload() { m_askNext = true; } // "Save image": where to?

    // What the address field gives: a URL as it is, a host (one dot, no space), an engine's
    // shortcut and words ("w kyoto"), else a search.
    Q_INVOKABLE QString urlFor(const QString &text) const;

    QVariantList dials() const { return m_dials; }
    // The top level's order, as the desktop's startpage plugin keeps it: "f:Folder", "u:url".
    QStringList dialOrder() const { return m_dialOrder; }
    Q_INVOKABLE bool hasDial(const QString &url) const;
    Q_INVOKABLE void addDial(const QString &url, const QString &title);
    Q_INVOKABLE void removeDial(const QString &url);
    Q_INVOKABLE void setDialTitle(const QString &url, const QString &title);
    Q_INVOKABLE QString dialThumb(const QString &url) const; // its icon's file, empty when none yet
    Q_INVOKABLE void saveThumb(const QString &url, const QString &tmpPath);
    // A tab's picture, kept for the next start: its file path (empty when none yet, unless
    // to save one).
    Q_INVOKABLE QString tabThumb(const QString &url, bool save = false) const;

    // Bookmarks: Falkon's tree. A ref names an item ("" the root), and stays right while rows
    // move; a folder's items: [{title, url, folder, separator, ref}].
    Q_INVOKABLE QVariantList bookmarkFolder(const QString &ref) const;
    Q_INVOKABLE QString bookmarkTitle(const QString &ref) const;
    Q_INVOKABLE bool isBookmarked(const QString &url) const;
    Q_INVOKABLE void toggleBookmark(const QString &url, const QString &title);
    Q_INVOKABLE void removeBookmark(const QString &ref);
    Q_INVOKABLE void editBookmark(const QString &ref, const QString &title, const QString &url);
    Q_INVOKABLE void addBookmarkFolder(const QString &ref, const QString &title);
    Q_INVOKABLE void moveBookmark(const QString &ref, const QString &folderRef);
    Q_INVOKABLE QVariantList searchBookmarks(const QString &text, int limit) const;

    Q_INVOKABLE void visit(const QString &url, const QString &title);
    Q_INVOKABLE QVariantList history(const QString &text, int limit) const; // newest first
    Q_INVOKABLE void findHistory(const QString &text, int limit); // the same, answered by historyFound
    Q_INVOKABLE void clearHistory();
    Q_INVOKABLE void removeHistory(const QString &url);

    // Site settings: Falkon's SiteSettingsManager (its site_settings table). url: any page of
    // the site. siteAttributes: the web settings for its pages, by their QML names, and "zoom"
    // (percent, 0: the default). siteOptions: [{column, name, kind (attribute, feature, cookies,
    // zoom), value}] for the site's page; setSiteOption: a value (0 default, 1 allow, 2 deny,
    // 3 ask; zoom: Falkon's level index, -1 default).
    Q_INVOKABLE QVariantMap siteAttributes(const QString &url) const;
    Q_INVOKABLE QVariantList siteOptions(const QString &url) const;
    Q_INVOKABLE void setSiteOption(const QString &url, const QString &column, int value);
    Q_INVOKABLE QStringList sitesWithSettings() const;
    Q_INVOKABLE QVariantList zoomLevels() const;
    // A page asks for a permission (camera, location...): granted or denied at once as the
    // site's settings say (true), or false: ask the user, then answerPermission().
    Q_INVOKABLE bool decidePermission(QWebEnginePermission permission);
    Q_INVOKABLE void answerPermission(QWebEnginePermission permission, bool allow, bool remember);
    Q_INVOKABLE QString permissionName(const QWebEnginePermission &permission) const;

    // Passwords: Falkon's AutoFill and PasswordManager (its autofill tables). A login form sent
    // in a page asks through passwordAsk (host, username, an update or not); the answer: 1 save,
    // 2 never on this site, 0 not now. fillScript(): the script that fills the page's form.
    QObject *webChannel() const;
    QObject *greasemonkey() const;
    // Falkon's web channel setup and form observer, for every page and frame (fuyo.qml puts
    // them in the web profile, in the application's script world).
    Q_INVOKABLE QStringList autofillScripts() const;
    Q_INVOKABLE void answerPassword(int answer);
    Q_INVOKABLE QString fillScript(const QString &url);
    Q_INVOKABLE QVariantList passwords();
    Q_INVOKABLE void removePassword(const QString &id);
    Q_INVOKABLE void removeAllPasswords();
    Q_INVOKABLE QStringList passwordExceptions() const;
    Q_INVOKABLE void removePasswordException(const QString &server);

    // A small picture's (the favicon's) most present vivid colour as #rrggbb, "" when none:
    // the desktop Tint plugin's dominant(), after Ryūgin's.
    Q_INVOKABLE QString dominant(const QImage &image) const;

    // Certificates the user let through, by host (Falkon's IgnoredSslHosts).
    Q_INVOKABLE bool sslAllowed(const QString &host) const;
    Q_INVOKABLE void allowSsl(const QString &host);

public slots:
    // Over D-Bus (dragon.fuyo /, as the launcher sends links: X-Maemo-Method): each URL in a
    // tab, Fuyō to the front (openRequested; "" for none).
    Q_SCRIPTABLE void openUrl(const QStringList &urls);
    // Sailfish's Transfers asks to cancel a download (createDownload's cancelMethod).
    Q_SCRIPTABLE void cancelTransfer(int id);

signals:
    void openRequested(const QString &url);
    void downloadStarted(const QString &name);
    void historyFound(const QString &text, const QVariantList &rows);
    void settingsChanged();
    void enginesChanged();
    void suggestions(const QString &text, const QStringList &completions);
    void engineAdded(const QString &name);
    void passwordAsk(const QString &host, const QString &username, bool update);
    void passwordsChanged();
    void downloadAsk(quint32 id, const QString &name, qint64 bytes);
    void dialsChanged();
    void bookmarksChanged();
    void downloadFinished(const QString &name, const QString &path, bool ok);

private:
    void loadDials();
    void fetchDialIcons();
    void fetchDialIcon(const QString &dial);
    void saveDials();
    BookmarkItem *bookmarkAt(const QString &ref) const;
    void loadEngines();
    bool hasEngine(const QString &name) const;
    QVariantMap engineFor(const QString &text, QString *words) const;
    OpenSearchEngine *m_suggest = nullptr;
    QString m_suggestFor;
    void apply();

    QString m_dir;
    QVariantMap m_settings;
    QVariantList m_engines;
    QQuickWebEngineProfile *m_profile = nullptr;
    QString m_engineAgent; // the engine's own user agent
    QHash<quint32, QPointer<QQuickWebEngineDownloadRequest>> m_asked;
    void addTransfer(QQuickWebEngineDownloadRequest *d);
    void startDownload(QQuickWebEngineDownloadRequest *d, const QString &folder);
    bool m_askNext = false;
    QHash<int, QPointer<QQuickWebEngineDownloadRequest>> m_transfers; // Transfers' ids
    mutable QMutex m_ioLock;
    Io m_io;
    std::atomic<int> m_cookies{0}; // 0 all, 1 no third-party, 2 none
    QVariantList m_dials;      // [{url, title}]
    QStringList m_dialOrder;
    QNetworkAccessManager *m_iconNet = nullptr;
    bool m_iconsDue = false; // a dialsChanged() on its way for the icons fetched
    Bookmarks *m_bookmarks = nullptr;
    QSqlDatabase m_db;
    History *m_history = nullptr;
    SiteSettingsManager *m_sites = nullptr;
    AutoFill *m_autofill = nullptr;
    QQmlWebChannel *m_channel = nullptr;
    GM_Manager *m_gm = nullptr;
    struct PendingLogin;
    PendingLogin *m_login = nullptr;
    void loadSiteCookies();
    QHash<QString, int> m_siteCookies; // server → Falkon's permission, for the cookie filter (the engine's thread)
};
