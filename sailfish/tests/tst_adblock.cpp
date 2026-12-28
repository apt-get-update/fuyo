// Falkon's AdBlock core as Fuyō uses it (blocker.cpp): rules parsed, then matched by AdBlockMatcher.
#include <QJSEngine>
#include <QTest>

#include "adblockmatcher.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"
#include "adblockscripts.h"

using Type = QWebEngineUrlRequestInfo::ResourceType;

class TestAdBlock : public QObject
{
    Q_OBJECT

private:
    AdBlockMatcher m_matcher;
    QVector<AdBlockRule*> m_rules;

    // The list's rules, as Blocker hands them to the matcher.
    void load(const QStringList &filters)
    {
        m_matcher.clear();
        qDeleteAll(m_rules);
        m_rules.clear();
        for (const QString &f : filters)
            m_rules.append(new AdBlockRule(f));
        m_matcher.update(m_rules);
    }

    // Runs a page script against a fake document; the text it sets, or the rules it queries.
    static QStringList runPageScript(const QString &script)
    {
        QJSEngine js;
        js.evaluate(QStringLiteral(
            "var seen = [];"
            "var document = {"
            "  getElementsByTagName: function () { return [{ appendChild: function () {} }]; },"
            "  createElement: function () { return { setAttribute: function () {}, appendChild: function () {} }; },"
            "  createTextNode: function (t) { seen.push(t); return {}; },"
            "  querySelectorAll: function (r) { seen.push(r); return []; } };"));
        const QJSValue result = js.evaluate(script);
        if (result.isError() || !js.globalObject().property(QStringLiteral("pwned")).isUndefined())
            return {QStringLiteral("ESCAPED")};
        return js.globalObject().property(QStringLiteral("seen")).toVariant().toStringList();
    }

    // As Blocker::interceptRequest() asks: lowercased host and encoded URL.
    bool blocked(const QString &page, const QString &url, Type type = Type::ResourceTypeScript) const
    {
        QWebEngineUrlRequestInfo info;
        info.m_firstPartyUrl = QUrl(page);
        info.m_requestUrl = QUrl(url);
        info.m_resourceType = type;
        const QUrl u(url);
        return m_matcher.match(AdBlockNeworkRequest(info), AdBlockRule::host(u),
                               QString::fromUtf8(u.toEncoded().toLower())) != nullptr;
    }

private slots:
    void cleanup()
    {
        load({});
    }

    void parsing_data()
    {
        QTest::addColumn<QString>("filter");
        QTest::addColumn<bool>("comment");
        QTest::addColumn<bool>("css");
        QTest::addColumn<bool>("exception");

        QTest::newRow("comment") << "! Title: EasyList" << true << false << false;
        QTest::newRow("domain") << "||ads.example.com^" << false << false << false;
        QTest::newRow("exception") << "@@||cdn.example.com^" << false << false << true;
        QTest::newRow("generic css") << "##.ad-banner" << false << true << false;
        QTest::newRow("site css") << "example.com##.promo" << false << true << false;
        QTest::newRow("css exception") << "example.com#@#.promo" << false << true << true;
    }

    void parsing()
    {
        QFETCH(QString, filter);
        QFETCH(bool, comment);
        QFETCH(bool, css);
        QFETCH(bool, exception);

        const AdBlockRule rule(filter);
        QCOMPARE(rule.isInternalDisabled(), comment); // a comment is no rule
        QCOMPARE(rule.isCssRule(), css);
        QCOMPARE(rule.isException(), exception);
    }

    void domainRule()
    {
        load({QStringLiteral("||ads.example.com^")});
        QVERIFY(blocked("https://site.org/", "https://ads.example.com/a.js"));
        QVERIFY(blocked("https://site.org/", "https://eu.ads.example.com/a.js"));
        QVERIFY(!blocked("https://site.org/", "https://notads.example.com/a.js"));
        QVERIFY(!blocked("https://site.org/", "https://example.com/a.js"));
    }

    // « Fuyō »: "||domain^" rules are found by the host's suffixes (AdBlockMatcher's hash).
    void domainRuleParentDomains()
    {
        load({QStringLiteral("||example.com^")});
        QVERIFY(blocked("https://site.org/", "https://a.b.example.com/x"));
        QVERIFY(!blocked("https://site.org/", "https://example.com.evil.net/x"));
    }

    void containsAndRegExpRules()
    {
        load({QStringLiteral("/ads/banner"), QStringLiteral("/track*.gif^")});
        QVERIFY(blocked("https://site.org/", "https://cdn.net/ads/banner.png"));
        QVERIFY(blocked("https://site.org/", "https://cdn.net/tracker1.gif?u=1"));
        QVERIFY(!blocked("https://site.org/", "https://cdn.net/news/banner.png"));
    }

    void exceptionWins()
    {
        load({QStringLiteral("||ads.example.com^"), QStringLiteral("@@||ads.example.com^$domain=good.org")});
        QVERIFY(!blocked("https://good.org/", "https://ads.example.com/a.js"));
        QVERIFY(blocked("https://other.org/", "https://ads.example.com/a.js"));
    }

    void thirdParty()
    {
        load({QStringLiteral("||tracker.net^$third-party")});
        QVERIFY(!blocked("https://tracker.net/", "https://tracker.net/t.js"));
        QVERIFY(!blocked("https://www.tracker.net/", "https://cdn.tracker.net/t.js"));
        QVERIFY(blocked("https://site.org/", "https://tracker.net/t.js"));
        QVERIFY(blocked("https://news.site.co.uk/", "https://tracker.net/t.js"));

        load({QStringLiteral("||tracker.co.uk^$third-party"), QStringLiteral("||self.org^$~third-party")});
        QVERIFY(!blocked("https://www.tracker.co.uk/", "https://cdn.tracker.co.uk/t.js"));
        QVERIFY(blocked("https://other.co.uk/", "https://tracker.co.uk/t.js"));
        QVERIFY(blocked("https://www.self.org/", "https://self.org/t.js"));
        QVERIFY(!blocked("https://site.org/", "https://self.org/t.js"));
    }

    void typeOptions()
    {
        load({QStringLiteral("/promo/*$image")});
        QVERIFY(blocked("https://site.org/", "https://cdn.net/promo/a.png", Type::ResourceTypeImage));
        QVERIFY(!blocked("https://site.org/", "https://cdn.net/promo/a.js", Type::ResourceTypeScript));
    }

    void domainOption()
    {
        load({QStringLiteral("/widget.js$domain=news.org|~sports.news.org")});
        QVERIFY(blocked("https://news.org/", "https://cdn.net/widget.js"));
        QVERIFY(blocked("https://www.news.org/", "https://cdn.net/widget.js"));
        QVERIFY(!blocked("https://sports.news.org/", "https://cdn.net/widget.js"));
        QVERIFY(!blocked("https://site.org/", "https://cdn.net/widget.js"));
    }

    void documentException()
    {
        load({QStringLiteral("@@||trusted.org^$document")});
        QVERIFY(m_matcher.adBlockDisabledForUrl(QUrl("https://trusted.org/page")));
        QVERIFY(!m_matcher.adBlockDisabledForUrl(QUrl("https://site.org/page")));
    }

    // « Fuyō »: EasyList's "@@$generichide,domain=..." (no pattern) only for those domains.
    void generichideOnlyForItsDomains()
    {
        load({QStringLiteral("@@$generichide,domain=a.com|b.com")});
        QVERIFY(m_matcher.genericElemHideDisabledForUrl(QUrl("https://a.com/")));
        QVERIFY(m_matcher.genericElemHideDisabledForUrl(QUrl("https://www.b.com/")));
        QVERIFY(!m_matcher.genericElemHideDisabledForUrl(QUrl("https://c.com/")));
    }

    void elementHiding()
    {
        load({QStringLiteral("##.ad-banner"), QStringLiteral("example.com##.promo")});
        QVERIFY(m_matcher.elementHidingRules().contains(QLatin1String(".ad-banner")));
        QVERIFY(!m_matcher.elementHidingRules().contains(QLatin1String(".promo")));
        QVERIFY(m_matcher.elementHidingRulesForDomain("example.com").contains(QLatin1String(".promo")));
        QVERIFY(m_matcher.elementHidingRulesForDomain("www.example.com").contains(QLatin1String(".promo")));
        QVERIFY(m_matcher.elementHidingRulesForDomain("other.com").isEmpty());
    }

    void elementHidingException()
    {
        load({QStringLiteral("##.ad-banner"), QStringLiteral("site.org#@#.ad-banner")});
        QVERIFY(!m_matcher.elementHidingRulesForDomain("site.org").contains(QLatin1String(".ad-banner")));
        QVERIFY(m_matcher.elementHidingRulesForDomain("other.org").contains(QLatin1String(".ad-banner")));
    }

    // « Fuyō »: uBlock's ":style()" becomes its own CSS rule, not a hidden selector.
    void styleRules()
    {
        load({QStringLiteral("##.overlay:style(opacity: 0 !important)"),
              QStringLiteral("example.com##.bar:style(top: 0)")});
        QVERIFY(m_matcher.elementHidingRules().contains(QLatin1String(".overlay{opacity: 0 !important}")));
        QVERIFY(m_matcher.elementHidingRulesForDomain("example.com").contains(QLatin1String(".bar{top: 0}")));
        QVERIFY(!m_matcher.elementHidingRules().contains(QLatin1String("display:none")));
    }

    // « Fuyō »: procedural selectors the engine cannot read are left out.
    void proceduralSelectorsDisabled_data()
    {
        QTest::addColumn<QString>("filter");
        QTest::addColumn<bool>("disabled");
        QTest::newRow("plain") << "example.com##.ad" << false;
        QTest::newRow("has-text") << "example.com##.post:has-text(Sponsored)" << true;
        QTest::newRow("scriptlet") << "example.com##+js(nobab)" << true;
        QTest::newRow("upward") << "example.com##.ad:upward(2)" << true;
        QTest::newRow("style") << "example.com##.ad:style(top: 0)" << false;
    }

    void proceduralSelectorsDisabled()
    {
        QFETCH(QString, filter);
        QFETCH(bool, disabled);
        QCOMPARE(AdBlockRule(filter).isInternalDisabled(), disabled);
    }

    // A filter list's selector stays a string in the scripts put in pages, whatever it holds.
    void pageScriptsKeepSelectorsQuoted_data()
    {
        QTest::addColumn<QString>("selector");
        QTest::newRow("quote") << QStringLiteral("a[title='x']");
        QTest::newRow("backslash quote") << QStringLiteral("a[x=\\'];pwned=1;//']");
        QTest::newRow("double quote") << QStringLiteral("a[x=\"\\\"\"]");
        QTest::newRow("newlines") << QStringLiteral("a\r\n\u2028\u2029b");
        QTest::newRow("script end") << QStringLiteral("</script><script>pwned=1</script>");
    }

    void pageScriptsKeepSelectorsQuoted()
    {
        QFETCH(QString, selector);
        QCOMPARE(runPageScript(AdBlockScripts::setCss(selector)), QStringList{selector});

        load({QStringLiteral("example.com##") + selector + QStringLiteral(" { remove: true; }")});
        QCOMPARE(runPageScript(AdBlockScripts::removeRulesScript(m_matcher.elementRemoveRulesForDomain(QStringLiteral("example.com")))),
                 QStringList{selector});
    }

    // "/…/" rules are regular expressions: their text is not a literal to find in the URL.
    void regExpRules()
    {
        load({QStringLiteral("/banner[0-9]+\\.(gif|png)/"), QStringLiteral("/^https?:\\/\\/[a-z]+\\.track\\.io\\//$script")});
        QVERIFY(blocked("https://site.org/", "https://cdn.net/banner12.png", Type::ResourceTypeImage));
        QVERIFY(!blocked("https://site.org/", "https://cdn.net/banner.png", Type::ResourceTypeImage));
        QVERIFY(blocked("https://site.org/", "https://abc.track.io/x.js"));
        QVERIFY(!blocked("https://site.org/", "https://abc.track.io/x.js", Type::ResourceTypeImage));
    }

    // Rules with the same text and other options: the search tree kept only the last one.
    void sameTextOtherOptions()
    {
        load({QStringLiteral("-ad-$image"), QStringLiteral("-ad-$script")});
        QVERIFY(blocked("https://site.org/", "https://cdn.net/x-ad-1.png", Type::ResourceTypeImage));
        QVERIFY(blocked("https://site.org/", "https://cdn.net/x-ad-1.js", Type::ResourceTypeScript));
        QVERIFY(!blocked("https://site.org/", "https://cdn.net/x-ad-1.css", Type::ResourceTypeStylesheet));
    }

    // "||domain/…" rules sit in the domain hash: the domain and its subdomains, nothing else.
    void domainPathRules()
    {
        load({QStringLiteral("||cdn.org/ads/*"), QStringLiteral("||Stats.IO^*/hit"), QStringLiteral("||px.net:8080/"),
              QStringLiteral("||open*.com/x"), QStringLiteral("/pixel/*/count?")});
        QVERIFY(blocked("https://site.org/", "https://cdn.org/ads/a.js"));
        QVERIFY(blocked("https://site.org/", "https://img.cdn.org/ads/a.js"));
        QVERIFY(!blocked("https://site.org/", "https://xcdn.org/ads/a.js"));
        QVERIFY(!blocked("https://site.org/", "https://cdn.org.evil.com/ads/a.js"));
        QVERIFY(!blocked("https://site.org/", "https://cdn.org/news/a.js"));
        QVERIFY(blocked("https://site.org/", "https://eu.stats.io/v1/hit"));
        QVERIFY(blocked("https://site.org/", "https://px.net:8080/a"));
        QVERIFY(blocked("https://site.org/", "https://openads.com/x"));
        QVERIFY(blocked("https://site.org/", "https://a.b/pixel/9/count?x=1"));
        QVERIFY(!blocked("https://site.org/", "https://a.b/pixel/9/total"));
    }

    // A list hides things; it writes no CSS of its own, and fetches nothing from the page.
    void hidingRulesStayInTheirRule()
    {
        load({QStringLiteral("##.a}body{color:red"), QStringLiteral("##.b:style(background: url(https://x.test/))"),
              QStringLiteral("##.c:style(background: U\\52L(https://x.test/))"), QStringLiteral("##.d:style(top: 0} body{color:red)"),
              QStringLiteral("##.ok"), QStringLiteral("##.fine:style(top: 0)")});
        const QString css = m_matcher.elementHidingRules();
        QVERIFY(css.contains(".ok") && css.contains(".fine{top: 0}"));
        for (const char *bad : {"body", "x.test", ".b", ".c", ".d"})
            QVERIFY2(!css.contains(QLatin1String(bad)), bad);
    }

    // "{" before "##": the selector's length came out negative.
    void malformedRemoveRule()
    {
        const AdBlockRule rule(QStringLiteral("a{ remove: true; }##b"));
        QVERIFY(!rule.isRemoveRule());
    }

    void rulesAreCaseInsensitive()
    {
        load({QStringLiteral("||Ads.Example.com^"), QStringLiteral("/Banner/"),
              QStringLiteral("||cdn.net^$domain=Site.ORG")});
        QVERIFY(blocked("https://site.org/", "https://ads.example.com/a.js"));
        QVERIFY(blocked("https://site.org/", "https://cdn.org/banner/a.png"));
        QVERIFY(blocked("https://site.org/", "https://cdn.net/a.js"));
        QVERIFY(!blocked("https://other.org/", "https://cdn.net/a.js"));
    }

    void subdomainWithRepeatedName()
    {
        load({QStringLiteral("||ex.com^")});
        QVERIFY(blocked("https://site.org/", "https://aex.com.ex.com/x"));
        QVERIFY(!blocked("https://site.org/", "https://aex.com/x"));
    }

    // Lists write non-Latin domains in ACE form (xn--…), some in Unicode: both match either host.
    void internationalDomains()
    {
        load({QStringLiteral("||xn--e1afmkfd.xn--p1ai^"), QStringLiteral("||bücher.de^"),
              QStringLiteral("||cdn.net^$domain=пример.рф")});
        QVERIFY(blocked("https://site.org/", "https://пример.рф/a.js"));
        QVERIFY(blocked("https://site.org/", "https://xn--e1afmkfd.xn--p1ai/a.js"));
        QVERIFY(blocked("https://site.org/", "https://www.bücher.de/a.js"));
        QVERIFY(blocked("https://www.пример.рф/", "https://cdn.net/a.js"));
        QVERIFY(!blocked("https://site.org/", "https://cdn.net/a.js"));
    }
};

QTEST_GUILESS_MAIN(TestAdBlock)
#include "tst_adblock.moc"
