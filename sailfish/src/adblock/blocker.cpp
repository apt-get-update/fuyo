#include "blocker.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"
#include "adblockscripts.h"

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
        if (!f.exists() || f.lastModified().daysTo(QDateTime::currentDateTime()) >= 4) {
            fetch(fileName(url), QUrl(url));
            stale = true;
        }
    }
    if (!stale || m_rules == nullptr)
        loadSoon();
}

void AdBlocker::fetch(const QString &name, const QUrl &url)
{
    ++m_pending;
    QNetworkReply *reply = m_net->get(QNetworkRequest(url));
    connect(reply, &QNetworkReply::finished, this, [this, reply, name] {
        reply->deleteLater();
        const QByteArray data = reply->readAll();
        if (reply->error() != QNetworkReply::NoError || !data.startsWith("[Adblock")) {
            qWarning("adblock: %s: %s", qPrintable(name), qPrintable(reply->errorString()));
        } else {
            QSaveFile f(m_dir + "/" + name);
            if (f.open(QIODevice::WriteOnly) && f.write(data) == data.size() && f.commit())
                m_fetched = true;
        }
        if (--m_pending == 0 && m_fetched) {
            m_fetched = false;
            loadSoon();
        }
    });
}

// Read off the main thread (EasyList is some 80 000 lines): the pages load meanwhile, unblocked.
void AdBlocker::loadSoon()
{
    const int gen = ++m_gen;
    QThread *t = QThread::create([this, gen, urls = m_urls] {
        auto *r = new Rules;
        for (const QString &url : urls)
            if (!read(r, m_dir + "/" + fileName(url), gen)) {
                delete r; // a newer read, or the app ends
                return;
            }
        r->matcher.update(r->all);
        if (!r->matcher.elementHidingRules().isEmpty())
            r->genericCss = AdBlockScripts::setCss(r->matcher.elementHidingRules());
        Rules *old = r;
        {
            QMutexLocker lock(&m_mutex);
            if (gen == m_gen) {
                qInfo("adblock: %lld rules", qint64(r->all.size()));
                old = m_rules;
                m_rules = r;
            }
        }
        delete old; // out of the lock: the pages' requests never wait on it
    });
    m_threads.removeAll(nullptr);
    m_threads.append(t);
    connect(t, &QThread::finished, t, &QObject::deleteLater);
    t->start(QThread::LowPriority);
}

bool AdBlocker::read(Rules *r, const QString &path, int gen) const
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return true;
    QTextStream in(&f);
    in.readLine(); // [Adblock Plus 2.0]
    while (!in.atEnd()) {
        if (gen != m_gen)
            return false;
        const QString line = in.readLine().trimmed();
        if (!line.isEmpty() && !line.startsWith('!'))
            r->all.append(new AdBlockRule(line, nullptr));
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
    const QString domain = url.host().toLower();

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
        && m_rules->matcher.match(request, url.host().toLower(), QString::fromUtf8(url.toEncoded().toLower()));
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
        const QString site = m.elementHidingRulesForDomain(url.host());
        if (!site.isEmpty())
            out << AdBlockScripts::setCss(site);
        const QString remove = m.elementRemoveRulesForDomain(url.host());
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
