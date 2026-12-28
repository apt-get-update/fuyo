// The AdBlock core's speed on a list the size of EasyList + EasyPrivacy (~60 000 rules): every
// request the phone loads goes through match(). run.sh bench builds it -O2, without sanitizers.
// The budgets are for this machine; the phone is several times slower.
#include <QElapsedTimer>
#include <QTest>
#include <malloc.h>

#include "adblockmatcher.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"

class TestBench : public QObject
{
    Q_OBJECT

private:
    QStringList m_filters;
    QVector<AdBlockRule*> m_rules;
    AdBlockMatcher m_matcher;
    QList<QWebEngineUrlRequestInfo> m_requests;
    double m_bytes = 0; // held for each rule

    const AdBlockRule *match(const QWebEngineUrlRequestInfo &info) const
    {
        const QUrl &u = info.m_requestUrl;
        return m_matcher.match(AdBlockNeworkRequest(info), AdBlockRule::host(u), QString::fromUtf8(u.toEncoded().toLower()));
    }

private slots:
    void initTestCase()
    {
        // One rule read as the app reads it, its text gone: what 60 000 of them hold in the end.
        const auto held = [] { return mallinfo2().uordblks + mallinfo2().hblkhd; };
        for (int i = 0; i < 6000; ++i) {
            const QString n = QString::number(i);
            m_filters << QStringLiteral("||ads") + n + QStringLiteral(".com^")
                      << QStringLiteral("||track") + n + QStringLiteral(".net^$third-party")
                      << QStringLiteral("/banner") + n + QStringLiteral("/*")
                      << QStringLiteral("-ad") + n + QStringLiteral("-300x250.")
                      << QStringLiteral("/pixel") + n + QStringLiteral("/*/count?")
                      << QStringLiteral("||cdn") + n + QStringLiteral(".org/ads/*$script,domain=site") + n + QStringLiteral(".com")
                      << QStringLiteral("@@||cdn") + n + QStringLiteral(".org^$image")
                      << QStringLiteral("##.ad-") + n
                      << QStringLiteral("site") + n + QStringLiteral(".com##.promo-") + n
                      << QStringLiteral("/^https?:\\/\\/[a-z]+") + n + QStringLiteral("\\.example\\/[0-9]+$/");
        }
        const size_t before = held();
        for (const QString &f : std::as_const(m_filters))
            m_rules.append(new AdBlockRule(f));
        m_matcher.update(m_rules);
        m_bytes = double(held() - before) / m_rules.size();

        // A page's requests: mostly ordinary ones, some to ad and tracker hosts.
        for (int i = 0; i < 1000; ++i) {
            const QString n = QString::number(i * 7 % 6000);
            QWebEngineUrlRequestInfo info;
            info.m_firstPartyUrl = QUrl(QStringLiteral("https://www.news") + n + QStringLiteral(".com/article/2026/12/07"));
            info.m_resourceType = QWebEngineUrlRequestInfo::ResourceTypeScript;
            switch (i % 5) {
            case 0: info.m_requestUrl = QUrl(QStringLiteral("https://static.news") + n + QStringLiteral(".com/js/app.") + n + QStringLiteral(".js?v=3")); break;
            case 1: info.m_requestUrl = QUrl(QStringLiteral("https://img.cdn") + n + QStringLiteral(".org/photos/2026/12/a.jpg")); break;
            case 2: info.m_requestUrl = QUrl(QStringLiteral("https://ads") + n + QStringLiteral(".com/serve?slot=top")); break;
            case 3: info.m_requestUrl = QUrl(QStringLiteral("https://px.track") + n + QStringLiteral(".net/collect?e=pageview&u=abc")); break;
            default: info.m_requestUrl = QUrl(QStringLiteral("https://fonts.example.net/css2?family=Noto+Sans:wght@400;700")); break;
            }
            m_requests << info;
        }
    }

    void cleanupTestCase()
    {
        m_matcher.clear();
        qDeleteAll(m_rules);
    }

    void parseRules()
    {
        QBENCHMARK {
            for (const QString &f : std::as_const(m_filters))
                delete new AdBlockRule(f);
        }
    }

    void updateMatcher()
    {
        AdBlockMatcher matcher;
        QBENCHMARK {
            matcher.update(m_rules);
        }
    }

    void match1000Requests()
    {
        int blocked = 0;
        QBENCHMARK {
            blocked = 0;
            for (const auto &info : std::as_const(m_requests))
                blocked += match(info) != nullptr;
        }
        QCOMPARE(blocked, 400);
    }

    void elementHidingForDomain()
    {
        QBENCHMARK {
            m_matcher.elementHidingRulesForDomain(QStringLiteral("www.site42.com"));
        }
    }

    // The lists stay in memory as long as Fuyō runs.
    void memory()
    {
        qInfo("memory: %.0f bytes per rule (budget 500)", m_bytes);
        QVERIFY(m_bytes < 500);
    }

    // Fails if a change makes the hot path much slower: each request is checked while it waits.
    void budget()
    {
        QElapsedTimer t;
        t.start();
        for (int round = 0; round < 20; ++round)
            for (const auto &info : std::as_const(m_requests))
                match(info);
        const double us = t.nsecsElapsed() / 1000.0 / (20 * m_requests.size());
        qInfo("match: %.2f us per request (budget 20 us)", us);
        QVERIFY(us < 20);

        t.start();
        for (int i = 0; i < 100; ++i)
            m_matcher.elementHidingRulesForDomain(QStringLiteral("www.site42.com"));
        const double ms = t.nsecsElapsed() / 1e6 / 100;
        qInfo("element hiding for a site: %.2f ms (budget 5 ms)", ms);
        QVERIFY(ms < 5);
    }
};

QTEST_GUILESS_MAIN(TestBench)
#include "tst_bench.moc"
