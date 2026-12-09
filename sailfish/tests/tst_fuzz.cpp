// Random and mutated inputs where Fuyō reads data it does not control: filter lists, bookmarks
// files, text put into page scripts. Built with AddressSanitizer and UBSan (run.sh), so a crash,
// a memory error or undefined behaviour fails it; seeded, so a failure comes back on the next run.
#include <QJSEngine>
#include <QLoggingCategory>
#include <QRandomGenerator>
#include <QTemporaryDir>
#include <QTest>

#include "adblockmatcher.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"
#include "adblockscripts.h"
#include "bookmarkitem.h"
#include "htmlimporter.h"
#include "qztools.h"

class TestFuzz : public QObject
{
    Q_OBJECT

private:
    QRandomGenerator m_random{20261207};
    const int m_iterations = qEnvironmentVariableIsSet("FUZZ_ITERATIONS") ? qEnvironmentVariableIntValue("FUZZ_ITERATIONS") : 20000;
    QTemporaryDir m_dir;

    int below(int n) { return int(m_random.bounded(quint32(n))); }

    // What AdBlockMatcher::match() must answer, without its tree and domain hash: every network
    // rule tried in turn, exceptions first.
    static bool blockedByScan(const QVector<AdBlockRule*> &rules, const AdBlockNeworkRequest &request,
                              const QString &domain, const QString &url)
    {
        bool blocked = false;
        for (const AdBlockRule *r : rules) {
            if (r->isInternalDisabled() || r->isUnsupportedRule() || r->isCssRule() || r->isDocument()
                || r->isRemoveRule() || r->isElemhide() || r->isGenerichide() || !r->networkMatch(request, domain, url))
                continue;
            if (r->isException())
                return false;
            blocked = true;
        }
        return blocked;
    }

    // Pieces of filter, URL and HTML syntax, and characters around them.
    QString piece(const QStringList &tokens)
    {
        static const QString chars = QStringLiteral("abc.-_/\\|^$*#@~,=:;()[]{}<>'\"!?&%+ \t\n\r") + QChar(0) + QChar(0xe9)
            + QChar(0x2028) + QChar(0xd800) + QStringLiteral("😀扶");
        if (below(3))
            return tokens.at(below(tokens.size()));
        return QString(chars.at(below(chars.size())));
    }

    QString randomText(const QStringList &tokens, int maxPieces)
    {
        QString s;
        for (int i = below(maxPieces + 1); i > 0; --i)
            s += piece(tokens);
        return s;
    }

private slots:
    void initTestCase()
    {
        // The parser's warnings on broken rules, thousands of them.
        QLoggingCategory::setFilterRules(QStringLiteral("*.debug=false\n*.warning=false"));
    }

    void adblockRules()
    {
        static const QStringList tokens = {
            QStringLiteral("||"), QStringLiteral("^"), QStringLiteral("|"), QStringLiteral("@@"), QStringLiteral("##"),
            QStringLiteral("#@#"), QStringLiteral("#$#"), QStringLiteral("#?#"), QStringLiteral("$"), QStringLiteral("*"),
            QStringLiteral("/"), QStringLiteral(","), QStringLiteral("~"), QStringLiteral("example.com"), QStringLiteral("ads"),
            QStringLiteral("xn--p1ai"), QStringLiteral("пример.рф"), QStringLiteral("third-party"), QStringLiteral("domain="),
            QStringLiteral("script"), QStringLiteral("image"), QStringLiteral("document"), QStringLiteral("generichide"),
            QStringLiteral("elemhide"), QStringLiteral("match-case"), QStringLiteral("rewrite=abp-resource:blank-js"),
            QStringLiteral("important"), QStringLiteral("{ remove: true; }"), QStringLiteral(":style("), QStringLiteral(":has-text("),
            QStringLiteral("+js("), QStringLiteral("/[a-z]+\\d{2,}(x|y)*?/"), QStringLiteral("(?:"), QStringLiteral("\\")};
        static const QStringList urls = {
            QStringLiteral("https://example.com/ads/a.js"), QStringLiteral("https://www.пример.рф/x?y=1&z=%22"),
            QStringLiteral("http://a.b.c.d.example.co.uk:8080/p/a/t/h"), QStringLiteral("wss://ads.example.com/"),
            QStringLiteral("https://192.168.1.1/"), QStringLiteral("https://[::1]/"), QStringLiteral("https://x/")};
        static const QList<QWebEngineUrlRequestInfo::ResourceType> types = {
            QWebEngineUrlRequestInfo::ResourceTypeMainFrame, QWebEngineUrlRequestInfo::ResourceTypeSubFrame,
            QWebEngineUrlRequestInfo::ResourceTypeScript, QWebEngineUrlRequestInfo::ResourceTypeImage,
            QWebEngineUrlRequestInfo::ResourceTypeXhr, QWebEngineUrlRequestInfo::ResourceTypeWebSocket,
            QWebEngineUrlRequestInfo::ResourceTypeUnknown};

        int requests = 0, blocked = 0;
        for (int round = 0; round < m_iterations / 20; ++round) {
            QVector<AdBlockRule*> rules;
            for (int i = 0; i < 20; ++i) {
                auto *rule = new AdBlockRule(randomText(tokens, 12));
                delete rule->copy();
                rules.append(rule);
            }
            AdBlockMatcher matcher;
            matcher.update(rules);
            for (int i = 0; i < 10; ++i) {
                QWebEngineUrlRequestInfo info;
                info.m_firstPartyUrl = QUrl(urls.at(below(urls.size())));
                info.m_requestUrl = QUrl(below(4) ? urls.at(below(urls.size())) : QStringLiteral("https://") + randomText(tokens, 6));
                info.m_resourceType = types.at(below(types.size()));
                const QUrl &u = info.m_requestUrl;
                const AdBlockNeworkRequest request(info);
                const QString domain = AdBlockRule::host(u), url = QString::fromUtf8(u.toEncoded().toLower());
                const bool hit = matcher.match(request, domain, url) != nullptr;
                if (hit != blockedByScan(rules, request, domain, url))
                    QFAIL(qPrintable(QStringLiteral("index and scan differ on ") + url));
                ++requests;
                blocked += hit;
                matcher.adBlockDisabledForUrl(u);
                matcher.genericElemHideDisabledForUrl(u);
                AdBlockScripts::setCss(matcher.elementHidingRulesForDomain(AdBlockRule::host(u)));
                AdBlockScripts::removeRulesScript(matcher.elementRemoveRulesForDomain(AdBlockRule::host(u)));
            }
            matcher.elementHidingRules();
            matcher.clear();
            qDeleteAll(rules);
        }
        qInfo("%d of %d requests blocked", blocked, requests);
        QVERIFY(blocked > requests / 20);
    }

    void bookmarksImport()
    {
        static const QStringList tokens = {
            QStringLiteral("<DL><p>"), QStringLiteral("</DL><p>"), QStringLiteral("<DT>"), QStringLiteral("<DT><H3>"),
            QStringLiteral("</H3>"), QStringLiteral("<DT><A HREF=\""), QStringLiteral("\">"), QStringLiteral("</A>"),
            QStringLiteral("https://example.com/?a=1&amp;b=2"), QStringLiteral("about:blank"), QStringLiteral("place:x"),
            QStringLiteral("&amp;"), QStringLiteral("&#"), QStringLiteral("&#x"), QStringLiteral("1114112;"),
            QStringLiteral("55296;"), QStringLiteral("d800;"), QStringLiteral("&lt;"), QStringLiteral("Title"), QStringLiteral("\n")};
        const QString path = m_dir.filePath(QStringLiteral("fuzz.html"));
        for (int i = 0; i < m_iterations / 10; ++i) {
            QFile file(path);
            QVERIFY(file.open(QFile::WriteOnly | QFile::Truncate));
            file.write(randomText(tokens, 60).toUtf8());
            file.close();

            HtmlImporter importer;
            importer.setPath(path);
            QVERIFY(importer.prepareImport());
            delete importer.importBookmarks();
        }
    }

    // Whatever the text, a JavaScript engine reads it back unchanged from between quotes.
    void escapeJsString()
    {
        QJSEngine js;
        for (int i = 0; i < m_iterations / 10; ++i) {
            QString text;
            for (int n = below(20); n > 0; --n)
                text += QChar(char16_t(below(8) ? below(0x80) : below(0x10000)));
            const QString got = js.evaluate(QLatin1Char('\'') + QzTools::escapeJsString(text) + QLatin1Char('\'')).toString();
            if (got != text)
                QFAIL(qPrintable(QStringLiteral("not read back: ") + QString::fromLatin1(text.toUtf8().toPercentEncoding())));
        }
    }
};

QTEST_GUILESS_MAIN(TestFuzz)
#include "tst_fuzz.moc"
