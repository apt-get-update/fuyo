#include "blocker.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"
#include "adblockscripts.h"
#include "fetched.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QElapsedTimer>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QSaveFile>
#include <QTextStream>
#include <QBuffer>
#include <QImage>
#include <QThread>
#include <QWebEngineUrlRequestInfo>
#include <QWebEngineUrlRequestJob>
#include <QWebEngineUrlScheme>
#include <malloc.h>

AdBlocker::Rules::~Rules()
{
    qDeleteAll(all);
}

AdBlocker::AdBlocker(const QString &dir, const QVariantMap &settings, QObject *parent)
    : QObject(parent)
    , m_dir(dir + "/adblock")
    , m_net(new QNetworkAccessManager(this))
{
    QDir().mkpath(m_dir);
    if (!QFile::exists(m_dir + "/custom.txt"))
        setCustomRules("! A site's \"get our app\" banner, and the room it keeps at the top\n"
                       "##.smartbanner\n##html.smartbanner-show:style(margin-top: 0 !important)\n");
    configure(settings);
}

AdBlocker::~AdBlocker()
{
    stop();
    delete m_rules;
}

void AdBlocker::stop()
{
    ++m_gen; // a read under way stops at its next line
    for (const QPointer<QThread> &t : std::as_const(m_threads))
        if (t)
            t->wait();
}

// A list's file: its name in the URL (easylist.txt), and a hash of the URL against clashes.
QString AdBlocker::fileName(const QString &url)
{
    return QCryptographicHash::hash(url.toUtf8(), QCryptographicHash::Sha1).toHex().left(8) + "-"
         + QUrl(url).fileName();
}

void AdBlocker::configure(const QVariantMap &settings)
{
    m_on = settings["adblock"].toBool();
    {
        QMutexLocker lock(&m_mutex);
        m_allowed = settings["adblockAllowed"].toStringList();
    }
    QStringList urls;
    for (const QVariant &l : settings["adblockLists"].toList())
        if (l.toMap()["on"].toBool())
            urls << l.toMap()["url"].toString();
    if (urls == m_urls)
        return;
    m_urls = urls;
    // The lists there now are read at once; those missing or old are fetched, then all are
    // read again, once, when the last one is in.
    bool stale = false;
    for (const QString &url : std::as_const(m_urls)) {
        const QFileInfo f(m_dir + "/" + fileName(url));
        if (f.exists())
            note(url, {{"updated", f.lastModified()}});
        if (!f.exists() || f.lastModified().daysTo(QDateTime::currentDateTime()) >= 4) {
            stale = fetch(url) || stale;
        }
    }
    if (!stale || !m_loaded)
        loadSoon();
}

void AdBlocker::update()
{
    for (const QString &url : std::as_const(m_urls))
        if (!m_lists.value(url).toMap().value("fetching").toBool())
            fetch(url);
}

QString AdBlocker::customRules() const
{
    QFile f(m_dir + "/custom.txt");
    return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
}

void AdBlocker::setCustomRules(const QString &text)
{
    QSaveFile f(m_dir + "/custom.txt");
    if (f.open(QIODevice::WriteOnly) && f.write(text.toUtf8()) >= 0 && f.commit() && m_loaded)
        loadSoon(); // not at start: configure() reads them
}

void AdBlocker::note(const QString &url, const QVariantMap &change)
{
    QVariantMap l = m_lists.value(url).toMap();
    l.insert(change);
    m_lists[url] = l;
    emit listsChanged();
}

bool AdBlocker::fetch(const QString &url)
{
    if (QUrl(url).scheme() != "https") { // anybody on the network could write the list
        note(url, {{"error", tr("not an https address")}});
        return false;
    }
    ++m_pending;
    note(url, {{"fetching", true}, {"error", ""}});
    QNetworkReply *reply = m_net->get(QNetworkRequest(QUrl(url)));
    limit(reply, 20 * 1024 * 1024);
    connect(reply, &QNetworkReply::finished, this, [this, reply, url] {
        reply->deleteLater();
        const QByteArray data = reply->readAll();
        QString error;
        // « Fuyō »: uBlock's and AdGuard's lists start with a comment ("! Title:"), not "[Adblock"
        if (reply->error() != QNetworkReply::NoError)
            error = reply->errorString();
        else if (!(data.startsWith("[Adblock") || data.startsWith("!")))
            error = tr("not an AdBlock list");
        else {
            QSaveFile f(m_dir + "/" + fileName(url));
            if (f.open(QIODevice::WriteOnly) && f.write(data) == data.size() && f.commit())
                m_fetched = true;
            else
                error = f.errorString();
        }
        if (!error.isEmpty())
            qWarning("adblock: %s: %s", qPrintable(url), qPrintable(error));
        note(url, error.isEmpty() ? QVariantMap{{"fetching", false}, {"updated", QDateTime::currentDateTime()}}
                                  : QVariantMap{{"fetching", false}, {"error", error}});
        if (--m_pending == 0 && m_fetched) {
            m_fetched = false;
            loadSoon();
        }
    });
    return true;
}

// Read off the main thread (EasyList is some 80 000 lines): the pages load meanwhile, unblocked.
void AdBlocker::loadSoon()
{
    const int gen = ++m_gen;
    QThread *t = QThread::create([this, gen, urls = m_urls] {
        auto *r = new Rules;
        QVariantMap counts; // url -> its rules
        for (const QString &url : urls) {
            const qint64 before = r->count;
            if (!read(r, m_dir + "/" + fileName(url), gen)) {
                delete r; // a newer read, or the app ends
                return;
            }
            counts[url] = r->count - before;
        }
        if (!read(r, m_dir + "/custom.txt", gen, false)) { // My rules
            delete r;
            return;
        }
        r->matcher.update(r->all);
        if (!r->matcher.elementHidingRules().isEmpty())
            r->genericCss = AdBlockScripts::setCss(r->matcher.elementHidingRules());
        Rules *old = r;
        {
            QMutexLocker lock(&m_mutex);
            if (gen == m_gen) {
                qInfo("adblock: %lld rules", r->count);
                old = m_rules;
                m_rules = r;
                m_loaded = true;
                QMetaObject::invokeMethod(this, [this, counts] {
                    for (auto it = counts.begin(); it != counts.end(); ++it)
                        note(it.key(), {{"rules", it.value()}});
                }, Qt::QueuedConnection);
            }
        }
        delete old; // out of the lock: the pages' requests never wait on it
        malloc_trim(0); // what the reading took goes back to the system
    });
    m_threads.removeAll(nullptr);
    m_threads.append(t);
    connect(t, &QThread::finished, t, &QObject::deleteLater);
    t->start(QThread::LowPriority);
}

bool AdBlocker::read(Rules *r, const QString &path, int gen, bool header) const
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return true;
    QTextStream in(&f);
    if (header)
        in.readLine(); // [Adblock Plus 2.0]
    while (!in.atEnd()) {
        if (gen != m_gen)
            return false;
        const QString line = in.readLine().trimmed();
        if (line.isEmpty() || line.startsWith('!'))
            continue;
        ++r->count;
        auto *rule = new AdBlockRule(line, nullptr);
        if (rule->isUnsupportedRule())
            delete rule;
        else
            r->all.append(rule);
    }
    return true;
}

// A site left alone: the page's host, or one of its parent domains, in the list.
bool AdBlocker::allowed(const QUrl &page) const
{
    const QString host = page.host().toLower();
    for (const QString &a : m_allowed)
        if (host == a || host.endsWith('.' + a))
            return true;
    return false;
}

// FUYO_PERF: the time each request's check takes, logged every 50 requests ("perf: adblock").
struct InterceptTimer {
    static inline const bool on = qEnvironmentVariableIsSet("FUYO_PERF");
    static inline qint64 total = 0, worst = 0;
    static inline int count = 0;
    QElapsedTimer t;
    InterceptTimer() { if (on) t.start(); }
    ~InterceptTimer()
    {
        if (!on)
            return;
        const qint64 ns = t.nsecsElapsed();
        total += ns;
        worst = qMax(worst, ns);
        if (++count % 50 == 0) {
            qInfo("perf: adblock %d requests, %.1f us each, worst %.1f us", count, total / 1000.0 / count, worst / 1000.0);
            worst = 0;
        }
    }
};

bool AdBlocker::intercept(QWebEngineUrlRequestInfo &info)
{
    const InterceptTimer timer;
    const QUrl url = info.requestUrl();
    const QString scheme = url.scheme();
    if (!m_on || (scheme != "http" && scheme != "https" && scheme != "ws" && scheme != "wss"))
        return false;
    const AdBlockNeworkRequest request(info);
    const QString urlString = QString::fromUtf8(url.toEncoded().toLower());
    const QString domain = AdBlockRule::host(url);

    QMutexLocker lock(&m_mutex);
    if (!m_rules || allowed(info.firstPartyUrl()) || m_rules->matcher.adBlockDisabledForUrl(info.firstPartyUrl()))
        return false;
    const AdBlockRule *hit = m_rules->matcher.match(request, domain, urlString);
    if (!hit)
        return false;
    if (!hit->rewriteUrl().isEmpty())
        info.redirect(hit->rewriteUrl());
    else
        info.block(true);
    return true;
}

bool AdBlocker::popupBlocked(const QUrl &page, const QUrl &url)
{
    if (!m_on || (url.scheme() != "http" && url.scheme() != "https"))
        return false;
    const AdBlockNeworkRequest request(page, url);
    QMutexLocker lock(&m_mutex);
    return m_rules && !allowed(page) && !m_rules->matcher.adBlockDisabledForUrl(page)
        && m_rules->matcher.match(request, AdBlockRule::host(url), QString::fromUtf8(url.toEncoded().toLower()));
}

QStringList AdBlocker::scripts(const QUrl &url)
{
    if (!m_on || (url.scheme() != "http" && url.scheme() != "https"))
        return {};
    QMutexLocker lock(&m_mutex);
    if (!m_rules || allowed(url))
        return {};
    const AdBlockMatcher &m = m_rules->matcher;
    QStringList out;
    if (!m.genericElemHideDisabledForUrl(url) && !m_rules->genericCss.isEmpty())
        out << m_rules->genericCss;
    if (!m.elemHideDisabledForUrl(url)) {
        const QString site = m.elementHidingRulesForDomain(AdBlockRule::host(url));
        if (!site.isEmpty())
            out << AdBlockScripts::setCss(site);
        const QString remove = m.elementRemoveRulesForDomain(AdBlockRule::host(url));
        if (!remove.isEmpty())
            out << AdBlockScripts::removeRulesScript(remove);
    }
    return out;
}

// --- abp-resource: (Falkon's AdBlockResourceSchemeHandler, Adblock Plus's resource names) -----

void AdBlockResources::registerScheme()
{
    QWebEngineUrlScheme scheme("abp-resource");
    scheme.setSyntax(QWebEngineUrlScheme::Syntax::Path);
    scheme.setFlags(QWebEngineUrlScheme::SecureScheme | QWebEngineUrlScheme::ContentSecurityPolicyIgnored
                    | QWebEngineUrlScheme::CorsEnabled);
    QWebEngineUrlScheme::registerScheme(scheme);
}

static QByteArray transparentPng(int width, int height)
{
    QImage image(width, height, QImage::Format_ARGB32);
    image.fill(Qt::transparent);
    QByteArray data;
    QBuffer buffer(&data);
    buffer.open(QIODevice::WriteOnly);
    image.save(&buffer, "PNG");
    return data;
}

void AdBlockResources::requestStarted(QWebEngineUrlRequestJob *job)
{
    const QString name = job->requestUrl().path();
    QByteArray type, data;
    if (name == "blank-text") type = "text/plain";
    else if (name == "blank-css") type = "text/css";
    else if (name == "blank-js") type = "application/javascript";
    else if (name == "blank-html") { type = "text/html"; data = "<!DOCTYPE html><html><head></head><body></body></html>"; }
    else if (name == "blank-mp3") {
        type = "audio/mpeg";
        data = QByteArray::fromBase64("/+MYxAAAAANIAAAAAExBTUUzLjk4LjIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
                                      "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA");
    } else if (name == "1x1-transparent-gif") {
        type = "image/gif";
        data = QByteArray::fromBase64("R0lGODlhAQABAIAAAP///wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==");
    } else if (name == "2x2-transparent-png") { type = "image/png"; data = transparentPng(2, 2); }
    else if (name == "3x2-transparent-png") { type = "image/png"; data = transparentPng(3, 2); }
    else if (name == "32x32-transparent-png") { type = "image/png"; data = transparentPng(32, 32); }
    else {
        job->fail(QWebEngineUrlRequestJob::UrlNotFound);
        return;
    }
    auto *buffer = new QBuffer(job);
    buffer->setData(data);
    job->reply(type, buffer);
}
