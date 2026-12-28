// Fuyō's links from outside (D-Bus openUrl, the command line): which schemes open (links.h).
#include <QTest>

#include "links.h"

class TestLinks : public QObject
{
    Q_OBJECT

private slots:
    void openable_data()
    {
        QTest::addColumn<QString>("url");
        QTest::addColumn<bool>("expected");
        QTest::newRow("http") << "http://example.org/" << true;
        QTest::newRow("https") << "https://example.org/a?b=1#c" << true;
        QTest::newRow("upper case") << "HTTPS://example.org/" << true;
        QTest::newRow("file") << "file:///home/defaultuser/Downloads/page.html" << true;
        QTest::newRow("about") << "about:blank" << true;
        QTest::newRow("empty") << "" << false;
        QTest::newRow("no scheme") << "example.org" << false;
        QTest::newRow("javascript") << "javascript:alert(1)" << false;
        QTest::newRow("javascript, upper case") << "JavaScript:alert(1)" << false;
        QTest::newRow("javascript, space first") << " javascript:alert(1)" << false;
        QTest::newRow("data") << "data:text/html,<script>alert(1)</script>" << false;
        QTest::newRow("view-source") << "view-source:file:///etc/passwd" << false;
        QTest::newRow("chrome") << "chrome://settings" << false;
        QTest::newRow("qrc") << "qrc:/x.html" << false;
        QTest::newRow("abp-resource") << "abp-resource:blank.js" << false;
        QTest::newRow("ftp") << "ftp://example.org/" << false;
    }

    void openable()
    {
        QFETCH(QString, url);
        QFETCH(bool, expected);
        QCOMPARE(::openable(url), expected);
    }

    void external()
    {
        for (const char *url : {"tel:112", "SMS:112", "intent://x#Intent;end", "mailto:a@b.test", "market://x"})
            QVERIFY2(::external(QUrl(url)), url);
        for (const char *url : {"https://a.test/", "HTTP://a.test/", "about:blank", "data:text/html,a", "blob:https://a.test/1", "a.html", ""})
            QVERIFY2(!::external(QUrl(url)), url);
    }

    void host()
    {
        QCOMPARE(hostOf(QUrl("https://bank.test@evil.test/x")), "evil.test");
        QCOMPARE(hostOf(QUrl("https://a.test:8443/x")), "a.test");
        QCOMPARE(hostOf(QUrl("https://a.test:8443/x"), true), "a.test:8443");
        QCOMPARE(hostOf(QUrl(QString::fromUtf8("https://b\u00fccher.de/"))), "xn--bcher-kva.de");
        QCOMPARE(hostOf(QUrl("about:blank"), true), "");
    }
};

QTEST_GUILESS_MAIN(TestLinks)
#include "tst_links.moc"
