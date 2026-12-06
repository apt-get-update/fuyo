#include "store.h"
#include "gm_manager.h"
#include "bookmarkitem.h"
#include "bookmarks.h"
#include "autofill.h"
#include "autofilljsobject.h"
#include "history.h"
#include "scripts.h"
#include "opensearchengine.h"
#include "opensearchreader.h"
#include "sitesettingsmanager.h"
#include "sqldatabase.h"

#include <algorithm>
#include <utility>

#include <QColor>
#include <QCryptographicHash>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJSValue>
#include <QJsonDocument>
#include <QSaveFile>
#include <QBuffer>
#include <QImageReader>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QTimer>
#include <QQmlWebChannel>
#include <QSettings>
#include <QSqlError>
#include <QSqlQuery>
#include <QUrl>
#include <QUrlQuery>
#include <QStandardPaths>
#include <QWebEngineCookieStore>
#include <QtWebEngineQuick/qquickwebenginedownloadrequest.h>
#include <QtWebEngineQuick/qquickwebengineprofile.h>

#include <QRegularExpression>

// The user agents, from the engine's own (so its Chrome version stays true): without Qt's
// "QtWebEngine/x" word, as Falkon's UserAgentManager; a phone's for mobile pages.
static QString desktopAgent(const QString &engine)
{
    return QString(engine).remove(QRegularExpression(QStringLiteral(" QtWebEngine/[^ ]+")));
}

static QString mobileAgent(const QString &engine)
{
    const QString chrome = QRegularExpression(QStringLiteral("Chrome/[^ ]+")).match(engine).captured();
    return "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) "
         + (chrome.isEmpty() ? QStringLiteral("Chrome/122.0.0.0") : chrome) + " Mobile Safari/537.36";
}

// Falkon's preferences, those that fit a phone, and their defaults (Falkon's where it has one).
static QVariantMap defaults()
{
    const auto list = [](const char *title, const char *url) {
        return QVariantMap{{"title", title}, {"url", url}, {"on", true}};
    };
    return {
        // Start: the last session's tabs ("session"), else the Speed Dial ("speeddial").
        {"startup", "session"},
        // Browsing: zoom in percent; desktop: a desktop browser's user agent.
        {"javascript", true}, {"images", true}, {"zoom", 100}, {"desktop", false},
        // Search: the default engine's name.
        {"engine", "SearXNG"}, {"suggestions", true},
        // Privacy: cookies 0 all, 1 no third-party, 2 none.
        {"history", true}, {"passwords", true}, {"fillPasswords", true}, {"cookies", 0}, {"clearOnExit", false},
        // Cookie banners refused by themselves (DuckDuckGo's autoconsent, data/autoconsent.js).
        {"cookieBanners", true},
        // AdBlock: Falkon's subscriptions [{title, url, on}] and the sites left alone.
        {"adblock", true},
        {"adblockLists", QVariantList{list("EasyList", "https://easylist.to/easylist/easylist.txt"),
                                      list("EasyPrivacy", "https://easylist.to/easylist/easyprivacy.txt")}},
        {"adblockAllowed", QVariantList{}},
        // Downloads.
        {"downloads", QStandardPaths::writableLocation(QStandardPaths::DownloadLocation)}, {"downloadAsk", false},
        // The site's colour; the camera's notch hidden in a black band; YouTube on Invidious
        // (empty: YouTube itself).
        {"tint", true}, {"notch", false}, {"invidious", "https://yewtu.be"},
        // The sites whose bad certificate the user let through (Falkon's IgnoredSslHosts).
        {"sslAllowed", QVariantList{}},
    };
}

// A login form sent in a page, waiting for the user's answer (Falkon's AutoFillNotification).
struct Store::PendingLogin {
    QUrl url;
    PageFormData form;
    PasswordEntry update;
};

static QVariant readJson(const QString &path)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QJsonDocument::fromJson(f.readAll()).toVariant();
}

static void writeJson(const QString &path, const QVariant &data)
{
    QSaveFile f(path);
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument::fromVariant(data).toJson());
        f.commit();
    }
}

Store::Store(const QString &dir, const QString &schema, QObject *parent)
    : QObject(parent)
    , m_dir(dir)
{
    QDir().mkpath(m_dir + "/thumbs");
    QSettings s(m_dir + "/fuyo.conf", QSettings::IniFormat);
    const QVariantMap d = defaults();
    for (auto it = d.begin(); it != d.end(); ++it) {
        QVariant v = s.value(it.key(), it.value());
        if (it.value().typeId() == QMetaType::QVariantList) // the ini gives one item as text, none as nothing
            v = v.typeId() == QMetaType::QString ? (v.toString().isEmpty() ? QVariantList{} : QVariantList{v})
              : v.isValid() ? v.toList() : QVariantList{};
        else if (v.metaType() != it.value().metaType())
            v.convert(it.value().metaType()); // the ini gives "false" as text
        m_settings[it.key()] = v;
    }
    apply();

    m_db = QSqlDatabase::addDatabase("QSQLITE");
    m_db.setDatabaseName(m_dir + "/browsedata.db");
    if (m_db.open()) {
        // Falkon's own tables (data/browsedata.sql, unchanged), so a desktop profile's file
        // reads here too; the ones already there are kept.
        QFile f(schema);
        f.open(QIODevice::ReadOnly);
        QString sql;
        for (const QString &line : QString::fromUtf8(f.readAll()).split('\n'))
            if (!line.startsWith("--"))
                sql += line + '\n';
        QSqlQuery q(m_db);
        // Write-ahead log: the screen's reads never wait on the history's writes (Falkon's
        // worker threads), and a write syncs to flash less often.
        q.exec("PRAGMA journal_mode=WAL");
        q.exec("PRAGMA synchronous=NORMAL");
        for (QString statement : sql.split(';')) {
            statement.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ")
                .replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ")
                .replace("CREATE UNIQUE INDEX ", "CREATE UNIQUE INDEX IF NOT EXISTS ");
            if (!statement.trimmed().isEmpty() && !q.exec(statement))
                qWarning("browsedata: %s", qPrintable(q.lastError().text()));
        }
        SqlDatabase::instance()->setDatabase(m_db); // Falkon's queries off the main thread
    } else {
        qWarning("history: %s", qPrintable(m_db.lastError().text()));
    }
    // Falkon's site settings over Fuyō's: its global web settings are these.
    m_sites = new SiteSettingsManager(m_dir + "/fuyo.conf", [this](QWebEngineSettings::WebAttribute a) {
        switch (a) {
        case QWebEngineSettings::AutoLoadImages: return m_settings["images"].toBool();
        case QWebEngineSettings::JavascriptEnabled: return m_settings["javascript"].toBool();
        case QWebEngineSettings::LocalStorageEnabled:
        case QWebEngineSettings::FullScreenSupportEnabled:
        case QWebEngineSettings::PlaybackRequiresUserGesture:
        case QWebEngineSettings::ReadingFromCanvasEnabled: return true; // Qt's defaults
        default: return false; // scripts' own windows too, as Falkon (a tap on a link still opens one)
        }
    }, this);
    loadSiteCookies();
    connect(m_sites, &SiteSettingsManager::changed, this, [this] {
        loadSiteCookies();
        emit settingsChanged(); // the pages read their site's settings again
    });
    m_autofill = new AutoFill(this);
    m_autofill->loadSettings(m_settings["passwords"].toBool(), m_settings["fillPasswords"].toBool());
    connect(m_autofill, &AutoFill::saveRequested, this, [this](const QUrl &url, const PageFormData &form, const PasswordEntry &update) {
        delete m_login;
        m_login = new PendingLogin{url, form, update};
        emit passwordAsk(url.host(), form.username, update.isValid());
    });
    m_channel = new QQmlWebChannel(this);
    m_channel->registerObject(QStringLiteral("autoFill"), new AutoFillJsObject(m_autofill, this));
    // Falkon's GreaseMonkey, in Falkon's layout (<profile>/extensions/greasemonkey/: the scripts,
    // requires/, values.ini; <profile>/extensions/extensions.ini); its values' object on the
    // channel as Falkon's extra objects (qz_<name>: the page's external.extra.greasemonkey).
    QDir().mkpath(m_dir + "/extensions");
    m_gm = new GM_Manager(m_dir + "/extensions", QFileInfo(schema).dir().filePath("greasemonkey"), this);
    m_channel->registerObject(QStringLiteral("qz_greasemonkey"), m_gm->jsObject());
    m_history = new History(this);
    m_history->setSaving(m_settings["history"].toBool());
    m_bookmarks = new Bookmarks(m_dir + "/bookmarks.json", QFileInfo(schema).dir().filePath("bookmarks.json"), this);
    for (auto signal : {&Bookmarks::bookmarkAdded, &Bookmarks::bookmarkRemoved, &Bookmarks::bookmarkChanged})
        connect(m_bookmarks, signal, this, &Store::bookmarksChanged);
    loadDials();
    loadEngines();
}

void Store::set(const QString &key, const QVariant &value)
{
    QVariant v = value;
    if (v.metaType() == QMetaType::fromType<QJSValue>()) // a list from the QML: plain lists and maps
        v = v.value<QJSValue>().toVariant();
    if (key == "invidious") { // "tube.example.org" works too
        QString u = v.toString().trimmed();
        if (!u.isEmpty() && !u.contains("://"))
            u = "https://" + u;
        while (u.endsWith('/'))
            u.chop(1);
        v = u;
    }
    if (m_settings.value(key) == v)
        return;
    m_settings[key] = v;
    QSettings(m_dir + "/fuyo.conf", QSettings::IniFormat).setValue(key, v);
    apply();
    emit settingsChanged();
    if (key == "engine")
        emit enginesChanged();
}

// The settings that live outside the QML: the interceptor's, the profile's.
// The session: session.json {"urls": [...], "current": n}, apart from the settings (it changes
// at each tab; the settings' readers need not hear it). Before it: fuyo.conf's session keys.
QVariantMap Store::session() const
{
    const QVariant json = readJson(m_dir + "/session.json");
    if (json.isValid())
        return json.toMap();
    QSettings s(m_dir + "/fuyo.conf", QSettings::IniFormat);
    const QVariant urls = s.value("session");
    const bool text = urls.typeId() == QMetaType::QString; // the ini gives one item as text
    return {{"urls", text ? (urls.toString().isEmpty() ? QVariantList{} : QVariantList{urls}) : urls.toList()},
            {"current", s.value("sessionCurrent", 0).toInt()}};
}

void Store::saveSession(const QVariantList &urls, int current)
{
    writeJson(m_dir + "/session.json", QVariantMap{{"urls", urls}, {"current", current}});
}

void Store::apply()
{
    {
        QMutexLocker lock(&m_ioLock);
        m_io = {m_settings["invidious"].toString()};
    }
    m_cookies = m_settings["cookies"].toInt();
    if (m_history)
        m_history->setSaving(m_settings["history"].toBool());
    if (m_autofill)
        m_autofill->loadSettings(m_settings["passwords"].toBool(), m_settings["fillPasswords"].toBool());
    if (m_profile)
        m_profile->setHttpUserAgent(m_settings["desktop"].toBool() ? desktopAgent(m_engineAgent) : mobileAgent(m_engineAgent));
}

Store::Io Store::io() const
{
    QMutexLocker lock(&m_ioLock);
    return m_io;
}

void Store::attach(QQuickWebEngineProfile *profile)
{
    m_profile = profile;
    m_engineAgent = profile->httpUserAgent();
    QTimer::singleShot(5000, this, &Store::fetchDialIcons); // after the first page
    m_gm->attach(profile->property("userScripts").value<QObject *>()); // the user scripts go in
    apply();
    // Falkon's own permissions per site, not Chromium's memory of them.
    profile->setPersistentPermissionsPolicy(QQuickWebEngineProfile::PersistentPermissionsPolicy::AskEveryTime);
    // Cookies, as Falkon's CookieJar::cookieFilter(): the cookie's own site (its origin) denied
    // first, then third parties when blocked, then the site allowed, else the global setting.
    profile->cookieStore()->setCookieFilter([this](const QWebEngineCookieStore::FilterRequest &r) {
        int site;
        {
            QMutexLocker lock(&m_ioLock);
            site = m_siteCookies.value(SiteSettingsManager::adjustUrl(r.origin));
        }
        const int c = m_cookies;
        if (site == SiteSettingsManager::Deny || (c == 1 && r.thirdParty))
            return false;
        return site == SiteSettingsManager::Allow || c != 2;
    });
    // Downloads: to the Downloads folder, or where the user says first (the setting, "Save
    // image"); a notice once it goes, and when done.
    connect(profile, &QQuickWebEngineProfile::downloadRequested, this, [this](QQuickWebEngineDownloadRequest *d) {
        if (m_settings["downloadAsk"].toBool() || std::exchange(m_askNext, false)) {
            m_asked[d->id()] = d;
            emit downloadAsk(d->id(), d->downloadFileName(), d->totalBytes());
        } else {
            startDownload(d, m_settings["downloads"].toString());
        }
    });
}

void Store::startDownload(QQuickWebEngineDownloadRequest *d, const QString &folder)
{
    QDir().mkpath(folder);
    d->setDownloadDirectory(folder);
    emit downloadStarted(d->downloadFileName());
    connect(d, &QWebEngineDownloadRequest::isFinishedChanged, this, [this, d] {
        emit downloadFinished(d->downloadFileName(), QDir(d->downloadDirectory()).filePath(d->downloadFileName()),
                              d->state() == QWebEngineDownloadRequest::DownloadCompleted);
    });
    d->accept();
    addTransfer(d);
}

// A download in Sailfish's Transfers (Settings › Transfers), as Jolla's browser: its progress,
// its end; a cancel there cancels it (over D-Bus, cancelTransfer).
static QDBusMessage transferCall(const QString &method, const QVariantList &args)
{
    QDBusMessage m = QDBusMessage::createMethodCall("org.nemo.transferengine", "/org/nemo/transferengine",
                                                    "org.nemo.transferengine", method);
    m.setArguments(args);
    return m;
}

void Store::addTransfer(QQuickWebEngineDownloadRequest *d)
{
    QDBusConnection bus = QDBusConnection::sessionBus();
    const QString path = QDir(d->downloadDirectory()).filePath(d->downloadFileName());
    const QDBusMessage reply = bus.call(transferCall("createDownload", {
        d->downloadFileName(), QStringLiteral("/usr/share/icons/hicolor/86x86/apps/fuyo.png"),
        QStringLiteral("/usr/share/icons/hicolor/86x86/apps/fuyo.png"), path,
        d->mimeType(), qlonglong(qMax<qint64>(0, d->totalBytes())),
        QStringList{"dragon.fuyo", "/", "dragon.fuyo"}, QStringLiteral("cancelTransfer"), QString()}), QDBus::Block, 2000);
    if (reply.type() != QDBusMessage::ReplyMessage || reply.arguments().isEmpty()) {
        qWarning("transfers: %s", qPrintable(reply.errorMessage()));
        return;
    }
    const int id = reply.arguments().first().toInt();
    m_transfers[id] = d;
    bus.call(transferCall("startTransfer", {id}), QDBus::NoBlock);
    auto *percent = new int(-1);
    connect(d, &QWebEngineDownloadRequest::receivedBytesChanged, this, [d, id, percent] {
        const qint64 total = d->totalBytes();
        const int p = total > 0 ? int(d->receivedBytes() * 100 / total) : -1;
        if (p < 0 || p == *percent)
            return;
        *percent = p;
        QDBusConnection::sessionBus().call(transferCall("updateTransferProgress", {id, p / 100.0}), QDBus::NoBlock);
    });
    connect(d, &QWebEngineDownloadRequest::isFinishedChanged, this, [this, d, id, percent] {
        delete percent;
        m_transfers.remove(id);
        // Sailfish's TransferStatus: 3 canceled, 4 finished, 5 interrupted.
        const auto state = d->state();
        const int status = state == QWebEngineDownloadRequest::DownloadCompleted ? 4
                         : state == QWebEngineDownloadRequest::DownloadCancelled ? 3 : 5;
        QDBusConnection::sessionBus().call(transferCall("finishTransfer", {id, status, d->interruptReasonString()}), QDBus::NoBlock);
    });
}

void Store::cancelTransfer(int id)
{
    if (QPointer<QQuickWebEngineDownloadRequest> d = m_transfers.value(id))
        d->cancel();
}

void Store::answerDownload(quint32 id, const QString &folder)
{
    QPointer<QQuickWebEngineDownloadRequest> d = m_asked.take(id);
    if (!d)
        return;
    if (folder.isEmpty())
        d->cancel();
    else
        startDownload(d, folder);
}

void Store::clearSiteData()
{
    if (!m_profile)
        return;
    m_profile->cookieStore()->deleteAllCookies();
    m_profile->clearHttpCache();
}

void Store::atExit()
{
    delete m_bookmarks; // Falkon's Bookmarks write their file as they go
    m_bookmarks = nullptr;
    if (!m_settings["clearOnExit"].toBool())
        return;
    clearHistory();
    clearSiteData();
}

// --- Search engines: Falkon's search_engines table ----------------------------------------

void Store::loadEngines()
{
    QSqlQuery q(m_db);
    q.exec("SELECT COUNT(*) FROM search_engines");
    // A first start: Falkon's way, a few to begin with (suggestion URLs: Falkon's own defaults,
    // and SearXNG's autocompleter).
    const std::tuple<const char *, const char *, const char *, const char *> seeds[] = {
        {"SearXNG", "https://search.disroot.org/search?q=%s", "s", "https://search.disroot.org/autocompleter?q=%s"},
        {"DuckDuckGo", "https://duckduckgo.com/?q=%s", "d", "https://ac.duckduckgo.com/ac/?q=%s&type=list"},
        {"Wikipedia", "https://en.m.wikipedia.org/w/index.php?search=%s", "w",
         "https://en.wikipedia.org/w/api.php?action=opensearch&search=%s&namespace=0"},
        {"Invidious", "https://yewtu.be/search?q=%s", "y", ""}};
    if (q.next() && q.value(0).toInt() == 0)
        for (const auto &[n, u, k, s] : seeds) {
            q.prepare("INSERT INTO search_engines (name, url, shortcut, suggestionsUrl) VALUES (?, ?, ?, ?)");
            q.addBindValue(n);
            q.addBindValue(u);
            q.addBindValue(k);
            q.addBindValue(s);
            q.exec();
        }
    m_engines.clear();
    q.exec("SELECT name, url, shortcut, suggestionsUrl, suggestionsParameters FROM search_engines ORDER BY id");
    while (q.next())
        m_engines.append(QVariantMap{{"name", q.value(0)}, {"url", q.value(1)}, {"shortcut", q.value(2)},
                                     {"suggestionsUrl", q.value(3)}, {"suggestionsParameters", q.value(4)}});
    emit enginesChanged();
}

bool Store::hasEngine(const QString &name) const
{
    return std::any_of(m_engines.begin(), m_engines.end(), [&](const QVariant &e) { return e.toMap()["name"] == name; });
}

// The engine and words for the address field's text: "w kyoto" (a shortcut), else the default.
QVariantMap Store::engineFor(const QString &text, QString *words) const
{
    QVariantMap engine;
    const QString name = m_settings["engine"].toString();
    for (const QVariant &e : m_engines)
        if (e.toMap()["name"].toString() == name || engine.isEmpty())
            engine = e.toMap();
    *words = text.trimmed();
    const int space = words->indexOf(' ');
    if (space > 0)
        for (const QVariant &e : m_engines)
            if (e.toMap()["shortcut"].toString() == words->left(space)) {
                engine = e.toMap();
                *words = words->mid(space + 1).trimmed();
            }
    return engine;
}

// Search suggestions: Falkon's OpenSearchEngine, as its address bar asks it (LocationCompleter).
void Store::suggest(const QString &text)
{
    QString words;
    const QVariantMap engine = engineFor(text, &words);
    if (!m_settings["suggestions"].toBool() || words.size() < 2 || engine["suggestionsUrl"].toString().isEmpty()) {
        emit suggestions(text, {});
        return;
    }
    if (!m_suggest) {
        m_suggest = new OpenSearchEngine(this);
        m_suggest->setNetworkAccessManager(new QNetworkAccessManager(this));
        connect(m_suggest, &OpenSearchEngine::suggestions, this, [this](const OpenSearchEngine::Suggestions &s) {
            emit suggestions(m_suggestFor, s.completions);
        });
    }
    m_suggestFor = text;
    m_suggest->setSuggestionsUrl(engine["suggestionsUrl"].toString());
    m_suggest->setSuggestionsParameters(engine["suggestionsParameters"].toByteArray());
    m_suggest->requestSuggestions(words);
}

// "Add search engine": the page's OpenSearch description (Falkon's OpenSearchReader), stored as
// Falkon's SearchEnginesManager::addEngine() stores it.
void Store::addEngineFrom(const QString &descriptionUrl)
{
    auto *net = new QNetworkAccessManager(this);
    QNetworkReply *reply = net->get(QNetworkRequest(QUrl(descriptionUrl)));
    connect(reply, &QNetworkReply::finished, this, [this, net, reply] {
        net->deleteLater();
        OpenSearchReader reader;
        OpenSearchEngine *engine = reply->error() == QNetworkReply::NoError ? reader.read(reply) : nullptr;
        if (!engine || !engine->isValid()) {
            delete engine;
            emit engineAdded(QString());
            return;
        }
        if (hasEngine(engine->name())) { // names are unique: the one there stays
            emit engineAdded(engine->name());
            delete engine;
            return;
        }
        QSqlQuery q(m_db);
        q.prepare("INSERT INTO search_engines (name, url, shortcut, suggestionsUrl, suggestionsParameters, postData) "
                  "VALUES (?, ?, '', ?, ?, ?)");
        q.addBindValue(engine->name());
        q.addBindValue(engine->searchUrl(QStringLiteral("searchstring")).toString().replace("searchstring", "%s"));
        q.addBindValue(engine->getSuggestionsUrl());
        q.addBindValue(engine->getSuggestionsParameters());
        q.addBindValue(engine->getPostData(QStringLiteral("searchstring")).replace("searchstring", "%s"));
        q.exec();
        emit engineAdded(engine->name());
        delete engine;
        loadEngines();
    });
}

QString Store::searchUrl() const
{
    QString words;
    const QString url = engineFor(QString(), &words)["url"].toString();
    return url.isEmpty() ? QStringLiteral("https://duckduckgo.com/?q=%s") : url;
}

void Store::saveEngine(const QString &old, const QString &name, const QString &url, const QString &shortcut,
                       const QString &suggestionsUrl)
{
    if (name.trimmed().isEmpty() || !url.contains("%s") || (name.trimmed() != old && hasEngine(name.trimmed())))
        return; // names are unique
    QSqlQuery q(m_db);
    if (old.isEmpty())
        q.prepare("INSERT INTO search_engines (name, url, shortcut, suggestionsUrl) VALUES (?, ?, ?, ?)");
    else
        q.prepare("UPDATE search_engines SET name = ?, url = ?, shortcut = ?, suggestionsUrl = ? WHERE name = ?");
    q.addBindValue(name.trimmed());
    q.addBindValue(url.trimmed());
    q.addBindValue(shortcut.trimmed());
    q.addBindValue(suggestionsUrl.trimmed());
    if (!old.isEmpty())
        q.addBindValue(old);
    q.exec();
    if (!old.isEmpty() && m_settings["engine"].toString() == old)
        set("engine", name.trimmed());
    loadEngines();
}

void Store::removeEngine(const QString &name)
{
    if (m_engines.size() < 2) // one stays
        return;
    QSqlQuery q(m_db);
    q.prepare("DELETE FROM search_engines WHERE name = ?");
    q.addBindValue(name);
    q.exec();
    loadEngines();
    if (m_settings["engine"].toString() == name && !m_engines.isEmpty())
        set("engine", m_engines[0].toMap()["name"]);
}

QString Store::urlFor(const QString &text) const
{
    const QString t = text.trimmed();
    if (t.isEmpty())
        return {};
    if (t.contains("://") || t.startsWith("about:") || t.startsWith("data:"))
        return t;
    if (!t.contains(' ') && (t.contains('.') || t.startsWith("localhost")))
        return "https://" + t;
    // A bookmark's keyword (Falkon's LocationBar::loadAction).
    if (const auto marked = m_bookmarks->searchKeyword(t); !marked.isEmpty())
        return marked.first()->urlString();
    QString words;
    QString s = engineFor(t, &words)["url"].toString();
    if (s.isEmpty())
        s = searchUrl(); // no engine at all
    return s.replace("%s", QString::fromUtf8(QUrl::toPercentEncoding(words)));
}

// --- Speed Dial: startpage.json {"dials": [{url, title}], "top": [...]} ----------------------

void Store::loadDials()
{
    const QVariantMap root = readJson(m_dir + "/startpage.json").toMap();
    m_dials = root.value("dials").toList();
    m_dialOrder = root.value("top").toStringList();
    if (m_dials.isEmpty()) // a first start: a few to begin with
        for (const auto &[u, t] : {std::pair{"https://forum.sailfishos.org", "Sailfish OS Forum"},
                                  std::pair{"https://kde.org", "KDE"},
                                  std::pair{"https://www.falkon.org", "Falkon"}})
            m_dials.append(QVariantMap{{"url", u}, {"title", t}});
}

void Store::saveDials()
{
    QVariantMap root = readJson(m_dir + "/startpage.json").toMap();
    root["dials"] = m_dials;
    writeJson(m_dir + "/startpage.json", root);
    emit dialsChanged();
}

static QString thumbName(const QString &url);

// The dials without an icon, once a run: fetched from their sites as the desktop's browsers do
// (the page's apple-touch-icon, else its icon link, else /favicon.ico) and kept as the dial's
// icon (dialThumb), as a page loading keeps its own (WebTab).
void Store::fetchDialIcons()
{
    if (!m_iconNet)
        m_iconNet = new QNetworkAccessManager(this);
    for (const QVariant &d : std::as_const(m_dials)) {
        const QString url = d.toMap().value("url").toString();
        if (url.startsWith("http") && dialThumb(url).isEmpty())
            fetchDialIcon(url);
    }
}

void Store::fetchDialIcon(const QString &dial)
{
    const auto get = [this](const QUrl &url) {
        QNetworkRequest request(url);
        if (m_profile) // as the pages ask: some sites turn Qt's own away
            request.setHeader(QNetworkRequest::UserAgentHeader, m_profile->httpUserAgent());
        return m_iconNet->get(request);
    };
    QNetworkReply *page = get(QUrl(dial));
    connect(page, &QNetworkReply::finished, this, [this, page, dial, get] {
        page->deleteLater();
        const QString html = QString::fromUtf8(page->read(512 * 1024));
        static const QRegularExpression link(R"(<link\b[^>]*>)", QRegularExpression::CaseInsensitiveOption);
        static const QRegularExpression rel(R"(\brel\s*=\s*["']?([^"'>]+))", QRegularExpression::CaseInsensitiveOption);
        static const QRegularExpression href(R"(\bhref\s*=\s*["']?([^"'\s>]+))", QRegularExpression::CaseInsensitiveOption);
        QUrl icon = page->url().resolved(QUrl("/favicon.ico"));
        int best = 0;
        for (auto it = link.globalMatch(html); it.hasNext();) {
            const QString tag = it.next().captured();
            const QStringList kinds = rel.match(tag).captured(1).toLower().split(' ', Qt::SkipEmptyParts);
            const int rank = kinds.contains("apple-touch-icon") ? 2 : kinds.contains("icon") ? 1 : 0;
            const QString h = href.match(tag).captured(1).replace("&amp;", "&");
            if (rank > best && !h.isEmpty()) {
                best = rank;
                icon = page->url().resolved(QUrl(h));
            }
        }
        QNetworkReply *reply = get(icon);
        connect(reply, &QNetworkReply::finished, this, [this, reply, dial] {
            reply->deleteLater();
            QByteArray data = reply->readAll();
            QBuffer buffer(&data);
            QImageReader reader(&buffer);
            if (reader.format().startsWith("svg"))
                reader.setScaledSize(QSize(64, 64));
            QImage image; // an .ico's largest
            do {
                const QImage next = reader.read();
                if (next.width() > image.width())
                    image = next;
            } while (reader.jumpToNextImage());
            if (image.isNull())
                return;
            if (image.width() > 64)
                image = image.scaled(64, 64, Qt::KeepAspectRatio, Qt::SmoothTransformation);
            if (!image.save(m_dir + "/thumbs/icon-" + thumbName(dial), "PNG") || m_iconsDue)
                return;
            m_iconsDue = true; // one refresh for the icons that come together
            QTimer::singleShot(500, this, [this] {
                m_iconsDue = false;
                emit dialsChanged();
            });
        });
    });
}

bool Store::hasDial(const QString &url) const
{
    for (const QVariant &d : m_dials)
        if (d.toMap().value("url").toString() == url)
            return true;
    return false;
}

void Store::addDial(const QString &url, const QString &title)
{
    if (url.isEmpty() || hasDial(url))
        return;
    m_dials.append(QVariantMap{{"url", url}, {"title", title.isEmpty() ? QUrl(url).host() : title}});
    saveDials();
}

void Store::setDialTitle(const QString &url, const QString &title)
{
    for (QVariant &d : m_dials)
        if (d.toMap().value("url").toString() == url) {
            QVariantMap m = d.toMap();
            m["title"] = title;
            d = m;
            saveDials();
            return;
        }
}

void Store::removeDial(const QString &url)
{
    for (int i = 0; i < m_dials.size(); ++i)
        if (m_dials[i].toMap().value("url").toString() == url) {
            m_dials.removeAt(i);
            QFile::remove(dialThumb(url));
            saveDials();
            return;
        }
}

static QString thumbName(const QString &url)
{
    return QString::fromLatin1(QCryptographicHash::hash(url.toUtf8(), QCryptographicHash::Sha1).toHex()) + ".png";
}

// A dial's icon (its tile), kept as its page loads.
QString Store::dialThumb(const QString &url) const
{
    const QString p = m_dir + "/thumbs/icon-" + thumbName(url);
    return QFile::exists(p) ? p : QString();
}

QString Store::tabThumb(const QString &url, bool save) const
{
    const QString p = m_dir + "/thumbs/tab-" + thumbName(url).replace(".png", ".jpg");
    return save || QFile::exists(p) ? p : QString();
}

void Store::saveThumb(const QString &url, const QString &tmpPath)
{
    const QString p = m_dir + "/thumbs/icon-" + thumbName(url);
    QFile::remove(p);
    if (QFile::rename(tmpPath, p))
        emit dialsChanged();
}

// --- Bookmarks: Falkon's Bookmarks (bookmarks.json); an item's ref: its address, looked up in ----
// the tree (never used unless found there), so it stays right while rows move.

static QString refOf(const BookmarkItem *item)
{
    return QString::number(quintptr(item), 16);
}

static BookmarkItem *findRef(BookmarkItem *folder, quintptr ref)
{
    for (BookmarkItem *child : folder->children()) {
        if (quintptr(child) == ref)
            return child;
        if (child->isFolder())
            if (BookmarkItem *found = findRef(child, ref))
                return found;
    }
    return nullptr;
}

BookmarkItem *Store::bookmarkAt(const QString &ref) const
{
    BookmarkItem *root = m_bookmarks->rootItem();
    return ref.isEmpty() ? root : findRef(root, ref.toULongLong(nullptr, 16));
}

QVariantList Store::bookmarkFolder(const QString &ref) const
{
    QVariantList out;
    BookmarkItem *folder = bookmarkAt(ref);
    if (!folder)
        return out;
    for (BookmarkItem *item : folder->children())
        out.append(QVariantMap{{"title", item->title()}, {"url", item->urlString()}, {"folder", item->isFolder()},
                               {"separator", item->isSeparator()}, {"ref", refOf(item)}});
    return out;
}

QString Store::bookmarkTitle(const QString &ref) const
{
    BookmarkItem *item = bookmarkAt(ref);
    return item ? item->title() : QString();
}

bool Store::isBookmarked(const QString &url) const
{
    return m_bookmarks->isBookmarked(QUrl(url));
}

// The ★: off removes the page's bookmarks, on adds it to the folder used last (Falkon's way).
void Store::toggleBookmark(const QString &url, const QString &title)
{
    const auto found = m_bookmarks->searchBookmarks(QUrl(url));
    if (!found.isEmpty()) {
        for (BookmarkItem *item : found)
            if (m_bookmarks->removeBookmark(item))
                delete item;
        return;
    }
    auto *item = new BookmarkItem(BookmarkItem::Url);
    item->setUrl(QUrl(url));
    item->setTitle(title.isEmpty() ? url : title);
    m_bookmarks->addBookmark(m_bookmarks->lastUsedFolder(), item);
}

void Store::removeBookmark(const QString &ref)
{
    BookmarkItem *item = bookmarkAt(ref);
    if (item && m_bookmarks->removeBookmark(item))
        delete item;
}

void Store::editBookmark(const QString &ref, const QString &title, const QString &url)
{
    BookmarkItem *item = bookmarkAt(ref);
    if (!item || !m_bookmarks->canBeModified(item))
        return;
    item->setTitle(title);
    if (item->isUrl())
        item->setUrl(QUrl(url));
    m_bookmarks->changeBookmark(item);
}

void Store::addBookmarkFolder(const QString &ref, const QString &title)
{
    BookmarkItem *parent = bookmarkAt(ref);
    if (!parent || !parent->isFolder() || title.trimmed().isEmpty())
        return;
    auto *item = new BookmarkItem(BookmarkItem::Folder);
    item->setTitle(title.trimmed());
    m_bookmarks->addBookmark(parent, item);
}

void Store::moveBookmark(const QString &ref, const QString &folderRef)
{
    BookmarkItem *item = bookmarkAt(ref), *folder = bookmarkAt(folderRef);
    if (!item || !folder || !folder->isFolder())
        return;
    for (BookmarkItem *f = folder; f; f = f->parent()) // not into itself
        if (f == item)
            return;
    if (m_bookmarks->removeBookmark(item))
        m_bookmarks->addBookmark(folder, item);
}

QVariantList Store::searchBookmarks(const QString &text, int limit) const
{
    QVariantList out;
    const auto found = m_bookmarks->searchBookmarks(text, limit);
    for (BookmarkItem *item : found)
        out.append(QVariantMap{{"title", item->title()}, {"url", item->urlString()}});
    return out;
}

// --- History: Falkon's table; date in ms since the epoch, as Falkon's -----------------------

void Store::visit(const QString &url, const QString &title)
{
    m_history->addHistoryEntry(QUrl(url), title); // Falkon's: off the main thread
}

// Each word in the address or the title, often and lately visited first, as Falkon's address
// bar (LocationCompleterModel) finds and ranks them; no words: the newest.
static QString historyQuery(const QString &text, QVariantList *binds)
{
    const QStringList words = text.split(' ', Qt::SkipEmptyParts);
    if (words.isEmpty())
        return QStringLiteral("SELECT url, title, date FROM history ORDER BY date DESC LIMIT ?");
    QStringList where;
    for (QString w : words) {
        where << "(url LIKE ? ESCAPE '!' OR title LIKE ? ESCAPE '!')";
        w.replace('!', "!!").replace('%', "!%").replace('_', "!_");
        *binds << "%" + w + "%" << "%" + w + "%";
    }
    return "SELECT url, title, date FROM history WHERE " + where.join(" AND ") + " ORDER BY count DESC, date DESC LIMIT ?";
}

static QVariantMap historyRow(const QVariant &url, const QVariant &title, const QVariant &date)
{
    return {{"url", url}, {"title", title}, {"date", date},
            {"when", QDateTime::fromMSecsSinceEpoch(date.toLongLong()).toString("dd/MM/yyyy HH:mm")}};
}

QVariantList Store::history(const QString &text, int limit) const
{
    QVariantList out, binds;
    if (!m_db.isOpen())
        return out;
    QSqlQuery q(m_db);
    q.prepare(historyQuery(text, &binds));
    for (const QVariant &b : std::as_const(binds))
        q.addBindValue(b);
    q.addBindValue(limit);
    q.exec();
    while (q.next())
        out.append(historyRow(q.value(0), q.value(1), q.value(2)));
    return out;
}

// The same off the screen's thread (Falkon's SqlQueryJob): historyFound(text, rows).
void Store::findHistory(const QString &text, int limit)
{
    QVariantList binds;
    auto *job = new SqlQueryJob(historyQuery(text, &binds), this);
    for (const QVariant &b : std::as_const(binds))
        job->addBindValue(b);
    job->addBindValue(limit);
    connect(job, &SqlQueryJob::finished, this, [this, text](SqlQueryJob *job) {
        QVariantList out;
        for (const QSqlRecord &r : job->records())
            out.append(historyRow(r.value(0), r.value(1), r.value(2)));
        job->deleteLater();
        emit historyFound(text, out);
    });
    job->start();
}

void Store::clearHistory()
{
    m_history->clearHistory();
}

void Store::removeHistory(const QString &url)
{
    m_history->deleteHistoryEntry(url);
}

bool Store::sslAllowed(const QString &host) const
{
    return m_settings["sslAllowed"].toStringList().contains(host);
}

void Store::allowSsl(const QString &host)
{
    QVariantList list = m_settings["sslAllowed"].toList();
    if (!list.contains(host))
        set("sslAllowed", list << host);
}

void Store::openUrl(const QStringList &urls)
{
    for (const QString &url : urls)
        emit openRequested(url);
    if (urls.isEmpty())
        emit openRequested(QString());
}

QString Store::dominant(const QImage &image) const
{
    // Hues in 36 bins, each pixel weighted by saturation x value; the heaviest bin's mean.
    double weight[36] = {}, sum[36][3] = {};
    for (int y = 0; y < image.height(); ++y)
        for (int x = 0; x < image.width(); ++x) {
            const QColor p = image.pixelColor(x, y);
            if (p.alphaF() < 0.5) continue;
            const float s = p.hsvSaturationF(), v = p.valueF();
            if (s < 0.2 || v < 0.15) continue;
            const int i = int(qMax(0.f, p.hsvHueF()) * 36) % 36;
            const double w = s * v;
            weight[i] += w;
            sum[i][0] += p.redF() * w; sum[i][1] += p.greenF() * w; sum[i][2] += p.blueF() * w;
        }
    const int best = int(std::max_element(weight, weight + 36) - weight);
    if (weight[best] < 0.5) return {};
    const double w = weight[best];
    return QColor::fromRgbF(sum[best][0] / w, sum[best][1] / w, sum[best][2] / w).name();
}

// --- Site settings: Falkon's SiteSettingsManager ---------------------------------------------

// Falkon's attributes by their names in the QML's WebEngineSettings.
static const QList<QPair<QWebEngineSettings::WebAttribute, const char *>> attributeNames = {
    {QWebEngineSettings::AutoLoadImages, "autoLoadImages"},
    {QWebEngineSettings::JavascriptEnabled, "javascriptEnabled"},
    {QWebEngineSettings::JavascriptCanOpenWindows, "javascriptCanOpenWindows"},
    {QWebEngineSettings::JavascriptCanAccessClipboard, "javascriptCanAccessClipboard"},
    {QWebEngineSettings::JavascriptCanPaste, "javascriptCanPaste"},
    {QWebEngineSettings::AllowWindowActivationFromJavaScript, "allowWindowActivationFromJavaScript"},
    {QWebEngineSettings::LocalStorageEnabled, "localStorageEnabled"},
    {QWebEngineSettings::FullScreenSupportEnabled, "fullScreenSupportEnabled"},
    {QWebEngineSettings::AllowRunningInsecureContent, "allowRunningInsecureContent"},
    {QWebEngineSettings::PlaybackRequiresUserGesture, "playbackRequiresUserGesture"},
    {QWebEngineSettings::ReadingFromCanvasEnabled, "readingFromCanvasEnabled"},
    {QWebEngineSettings::ForceDarkMode, "forceDarkMode"},
};

// Falkon's zoom levels (WebView::zoomLevels()), in percent.
static const QList<int> zooms = {30, 40, 50, 67, 80, 90, 100, 110, 120, 133, 150, 170, 200, 220, 233, 250, 270, 285, 300};

QVariantList Store::zoomLevels() const
{
    QVariantList out;
    for (int z : zooms)
        out << z;
    return out;
}

QVariantMap Store::siteAttributes(const QString &url) const
{
    QVariantMap out;
    const QUrl u(url);
    const auto attributes = m_sites->getWebAttributes(u);
    for (const auto &[a, name] : attributeNames)
        if (m_sites->getSupportedAttribute().contains(a))
            out[name] = attributes.contains(a) ? attributes[a] : m_sites->getDefaultPermission(a) == SiteSettingsManager::Allow;
    QUrl copy = u;
    const int level = SiteSettingsManager::adjustUrl(u).isEmpty() ? -1 : m_sites->getSiteSettings(copy).ZoomLevel;
    out["zoom"] = level >= 0 && level < zooms.size() ? zooms[level] : 0;
    return out;
}

QVariantList Store::siteOptions(const QString &url) const
{
    const QUrl u(url);
    QVariantList out;
    const auto option = [&](const QString &column, const QString &name, const char *kind, int value) {
        out << QVariantMap{{"column", column}, {"name", name}, {"kind", kind}, {"value", value}};
    };
    QUrl copy = u;
    option(m_sites->optionToSqlColumn(SiteSettingsManager::poZoomLevel), m_sites->getOptionName(SiteSettingsManager::poZoomLevel),
           "zoom", m_sites->getSiteSettings(copy).ZoomLevel);
    option(m_sites->optionToSqlColumn(SiteSettingsManager::poAllowCookies), m_sites->getOptionName(SiteSettingsManager::poAllowCookies),
           "cookies", m_sites->getPermission(SiteSettingsManager::poAllowCookies, u));
    for (const auto a : m_sites->getSupportedAttribute())
        option(m_sites->webAttributeToSqlColumn(a), m_sites->getOptionName(a), "attribute", m_sites->getPermission(a, u));
    for (const auto f : m_sites->getSupportedFeatures())
        option(m_sites->featureToSqlColumn(f), m_sites->getOptionName(f), "feature", m_sites->getPermission(f, u));
    return out;
}

void Store::setSiteOption(const QString &url, const QString &column, int value)
{
    m_sites->setOption(column, QUrl(url), value); // written off the main thread: changed() follows
}

QStringList Store::sitesWithSettings() const
{
    QStringList out;
    QSqlQuery q(m_db);
    q.exec("SELECT server FROM site_settings ORDER BY server");
    while (q.next())
        out << q.value(0).toString();
    return out;
}

void Store::loadSiteCookies()
{
    QHash<QString, int> cookies;
    QSqlQuery q(m_db);
    q.exec("SELECT server, allow_cookies FROM site_settings WHERE allow_cookies != 0");
    while (q.next())
        cookies[q.value(0).toString()] = q.value(1).toInt();
    QMutexLocker lock(&m_ioLock);
    m_siteCookies = cookies;
}

// Qt 6.8's permission types, as Falkon's features (QWebEnginePage::Feature).
static bool featureOf(QWebEnginePermission::PermissionType type, QWebEnginePage::Feature *feature)
{
    using T = QWebEnginePermission::PermissionType;
    switch (type) {
    case T::MediaAudioCapture: *feature = QWebEnginePage::MediaAudioCapture; return true;
    case T::MediaVideoCapture: *feature = QWebEnginePage::MediaVideoCapture; return true;
    case T::MediaAudioVideoCapture: *feature = QWebEnginePage::MediaAudioVideoCapture; return true;
    case T::DesktopVideoCapture: *feature = QWebEnginePage::DesktopVideoCapture; return true;
    case T::DesktopAudioVideoCapture: *feature = QWebEnginePage::DesktopAudioVideoCapture; return true;
    case T::MouseLock: *feature = QWebEnginePage::MouseLock; return true;
    case T::Notifications: *feature = QWebEnginePage::Notifications; return true;
    case T::Geolocation: *feature = QWebEnginePage::Geolocation; return true;
    default: return false;
    }
}

// As Falkon's HTML5PermissionsManager::requestPermissions().
bool Store::decidePermission(QWebEnginePermission permission)
{
    QWebEnginePage::Feature feature;
    if (!featureOf(permission.permissionType(), &feature))
        return false; // not one of Falkon's: ask each time
    auto p = m_sites->getPermission(feature, permission.origin());
    if (p == SiteSettingsManager::Default)
        p = m_sites->getDefaultPermission(feature);
    if (p == SiteSettingsManager::Allow)
        permission.grant();
    else if (p == SiteSettingsManager::Deny)
        permission.deny();
    return p == SiteSettingsManager::Allow || p == SiteSettingsManager::Deny;
}

void Store::answerPermission(QWebEnginePermission permission, bool allow, bool remember)
{
    QWebEnginePage::Feature feature;
    if (remember && featureOf(permission.permissionType(), &feature))
        m_sites->setOption(feature, permission.origin(), allow ? SiteSettingsManager::Allow : SiteSettingsManager::Deny);
    if (allow)
        permission.grant();
    else
        permission.deny();
}

QString Store::permissionName(const QWebEnginePermission &permission) const
{
    QWebEnginePage::Feature feature;
    if (featureOf(permission.permissionType(), &feature))
        return m_sites->getOptionName(feature);
    return permission.permissionType() == QWebEnginePermission::PermissionType::ClipboardReadWrite ? tr("Clipboard")
         : tr("Local fonts");
}

// --- Passwords: Falkon's AutoFill ------------------------------------------------------------

// As Falkon's AutoFillNotification: remember (or update), never on this site, or not now.
void Store::answerPassword(int answer)
{
    if (!m_login)
        return;
    if (answer == 1 && m_login->update.isValid())
        m_autofill->updateEntry(m_login->update);
    else if (answer == 1)
        m_autofill->addEntry(m_login->url, m_login->form);
    else if (answer == 2)
        m_autofill->blockStoringforUrl(m_login->url);
    delete m_login;
    m_login = nullptr;
    emit passwordsChanged();
}

QObject *Store::webChannel() const
{
    return m_channel;
}

QObject *Store::greasemonkey() const
{
    return m_gm;
}

QStringList Store::autofillScripts() const
{
    return {Scripts::setupWebChannel(), Scripts::setupFormObserver()};
}

QString Store::fillScript(const QString &url)
{
    QString script;
    m_autofill->completePage(QUrl(url), &script);
    return script;
}

QVariantList Store::passwords()
{
    QVariantList out;
    const auto entries = m_autofill->getAllFormData();
    for (const PasswordEntry &e : entries)
        out << QVariantMap{{"id", e.id.toString()}, {"host", e.host}, {"username", e.username}, {"password", e.password}};
    return out;
}

void Store::removePassword(const QString &id)
{
    const auto entries = m_autofill->getAllFormData();
    for (const PasswordEntry &e : entries)
        if (e.id.toString() == id)
            m_autofill->removeEntry(e);
    emit passwordsChanged();
}

void Store::removeAllPasswords()
{
    m_autofill->removeAllEntries();
    emit passwordsChanged();
}

QStringList Store::passwordExceptions() const
{
    QStringList out;
    QSqlQuery q(m_db);
    q.exec("SELECT server FROM autofill_exceptions ORDER BY server");
    while (q.next())
        out << q.value(0).toString();
    return out;
}

void Store::removePasswordException(const QString &server)
{
    QSqlQuery q(m_db);
    q.prepare("DELETE FROM autofill_exceptions WHERE server = ?");
    q.addBindValue(server);
    q.exec();
    emit passwordsChanged();
}
