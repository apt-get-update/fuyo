// Fuyō's ad blocker: Falkon's AdBlock core (adblockrule, adblocksearchtree: copied unchanged but
// for its ties to Falkon) over the subscriptions in the settings (EasyList and EasyPrivacy at
// first). The lists are kept in <data>/adblock/ and fetched again after 4 days. The sites left
// alone (Falkon's "Disable on this site") are checked apart from the rules, so a change needs
// no new read. Rules sorted and matched by Falkon's AdBlockMatcher; its element hiding (CSS)
// goes into each page once loaded (scripts(), as Falkon's AdBlockPlugin does). Rewrite rules
// point to Falkon's abp-resource: blanks, served by AdBlockResources.
#pragma once

#include <QList>
#include <QMutex>
#include <QObject>
#include <QPointer>
#include <QUrl>
#include <QVariantMap>
#include <QVector>
#include <QWebEngineUrlSchemeHandler>
#include <atomic>

#include "adblockmatcher.h"

class AdBlockRule;
class QNetworkAccessManager;
class QThread;
class QWebEngineUrlRequestInfo;

class AdBlocker : public QObject
{
    Q_OBJECT
    // Each list's state, by its URL: {updated (its file's date), rules (read), fetching, error}.
    Q_PROPERTY(QVariantMap lists READ lists NOTIFY listsChanged)
public:
    AdBlocker(const QString &dir, const QVariantMap &settings, QObject *parent = nullptr);
    ~AdBlocker() override;
    void stop(); // a read under way stops, and is waited for (as the app ends)

    // From the request interceptor (in Qt 6.8, on the GUI thread): true when the request was
    // blocked or redirected.
    bool intercept(QWebEngineUrlRequestInfo &info);
    // From the settings: adblock (on/off), adblockLists [{title, url, on}], adblockAllowed [host].
    void configure(const QVariantMap &settings);
    // The page's element hiding, as scripts to run in it once loaded (none when off there).
    Q_INVOKABLE QStringList scripts(const QUrl &url);
    // A new window the page opens: true when a $popup rule blocks it (Falkon's
    // AdBlockPlugin::newWindowRequested()).
    Q_INVOKABLE bool popupBlocked(const QUrl &page, const QUrl &url);
    QVariantMap lists() const { return m_lists; }
    Q_INVOKABLE void update(); // every list switched on, fetched again now
    // My rules (Falkon's Custom Rules): one rule per line in <data>/adblock/custom.txt, read with
    // the lists; at first the smart banners' ("get our app") fix for every site.
    Q_INVOKABLE QString customRules() const;
    Q_INVOKABLE void setCustomRules(const QString &text);

signals:
    void listsChanged();

private:
    struct Rules {
        QVector<AdBlockRule *> all; // those the matcher can use
        qint64 count = 0;           // the lists' rules, the others too
        AdBlockMatcher matcher;
        QString genericCss; // the script of the rules for every site, made once
        ~Rules();
    };
    bool read(Rules *r, const QString &path, int gen, bool header = true) const;
    void loadSoon();
    bool fetch(const QString &url); // false: refused
    void note(const QString &url, const QVariantMap &change); // into m_lists
    bool allowed(const QUrl &page) const; // under m_mutex
    static QString fileName(const QString &url);

    std::atomic<bool> m_on{true};
    std::atomic<int> m_gen{0}; // the newest read
    std::atomic<bool> m_loaded{false}; // m_rules is there
    QStringList m_urls;        // the lists switched on
    int m_pending = 0;         // lists being fetched: read again once all are in
    bool m_fetched = false;    // one of them came in
    QString m_dir;
    QNetworkAccessManager *m_net;
    QList<QPointer<QThread>> m_threads;
    QMutex m_mutex;            // guards m_rules and m_allowed
    Rules *m_rules = nullptr;
    QStringList m_allowed;     // the sites left alone
    QVariantMap m_lists;       // lists()
};

// The abp-resource: scheme (Falkon's AdBlockResourceSchemeHandler): the blank files a rewrite
// rule puts in place of a script, a style, a page, a sound or an image.
class AdBlockResources : public QWebEngineUrlSchemeHandler
{
public:
    using QWebEngineUrlSchemeHandler::QWebEngineUrlSchemeHandler;
    static void registerScheme(); // before the engine starts
    void requestStarted(QWebEngineUrlRequestJob *job) override;
};
