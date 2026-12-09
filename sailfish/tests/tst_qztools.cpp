// Falkon's file name helpers (downloads, saved images, bookmarks export).
#include <QFile>
#include <QJSEngine>
#include <QTemporaryDir>
#include <QTest>

#include "qztools.h"

class TestQzTools : public QObject
{
    Q_OBJECT

private slots:
    void escapeJsString_data()
    {
        QTest::addColumn<QString>("text");
        QTest::newRow("plain") << QStringLiteral("hello");
        QTest::newRow("quotes") << QStringLiteral("it's \"x\"");
        QTest::newRow("backslashes") << QStringLiteral("a\\'b\\\\");
        QTest::newRow("controls") << QStringLiteral("a\nb\rc\td") + QChar(0) + QChar(0x1f);
        QTest::newRow("separators") << QStringLiteral("a\u2028b\u2029c");
        QTest::newRow("script end") << QStringLiteral("</script>");
        QTest::newRow("unicode") << QStringLiteral("扶揺 😀");
    }

    // In both kinds of quotes, a JavaScript engine reads the text back unchanged.
    void escapeJsString()
    {
        QFETCH(QString, text);
        const QString escaped = QzTools::escapeJsString(text);
        QVERIFY(!escaped.contains(QLatin1String("</")));
        QJSEngine js;
        QCOMPARE(js.evaluate(QLatin1Char('\'') + escaped + QLatin1Char('\'')).toString(), text);
        QCOMPARE(js.evaluate(QLatin1Char('"') + escaped + QLatin1Char('"')).toString(), text);
    }

    void filterCharsFromFilename_data()
    {
        QTest::addColumn<QString>("name");
        QTest::addColumn<QString>("expected");
        QTest::newRow("plain") << "photo.jpg" << "photo.jpg";
        QTest::newRow("slash") << "a/b.txt" << "a-b.txt";
        QTest::newRow("forbidden") << "a\\:*?\"<>|b.txt" << "ab.txt";
        QTest::newRow("unicode") << "扶揺.png" << "扶揺.png";
    }

    void filterCharsFromFilename()
    {
        QFETCH(QString, name);
        QFETCH(QString, expected);
        QCOMPARE(QzTools::filterCharsFromFilename(name), expected);
    }

    void getFileNameFromUrl_data()
    {
        QTest::addColumn<QUrl>("url");
        QTest::addColumn<QString>("expected");
        QTest::newRow("file") << QUrl("https://example.org/img/cat.png") << "cat.png";
        QTest::newRow("query and fragment") << QUrl("https://example.org/a/doc.pdf?x=1#p2") << "doc.pdf";
        QTest::newRow("trailing slash") << QUrl("https://example.org/dir/") << "dir";
        QTest::newRow("host only") << QUrl("https://example.org/") << "example.org";
        QTest::newRow("port") << QUrl("https://example.org:8443/f.txt") << "f.txt";
    }

    void getFileNameFromUrl()
    {
        QFETCH(QUrl, url);
        QFETCH(QString, expected);
        QCOMPARE(QzTools::getFileNameFromUrl(url), expected);
    }

    void ensureUniqueFilename()
    {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString name = dir.filePath(QStringLiteral("cat.png"));
        QCOMPARE(QzTools::ensureUniqueFilename(name), name);

        QFile(name).open(QFile::WriteOnly);
        QCOMPARE(QzTools::ensureUniqueFilename(name), dir.filePath(QStringLiteral("cat(1).png")));

        QFile(dir.filePath(QStringLiteral("cat(1).png"))).open(QFile::WriteOnly);
        QCOMPARE(QzTools::ensureUniqueFilename(name), dir.filePath(QStringLiteral("cat(2).png")));

        const QString noSuffix = dir.filePath(QStringLiteral("README"));
        QFile(noSuffix).open(QFile::WriteOnly);
        QCOMPARE(QzTools::ensureUniqueFilename(noSuffix), dir.filePath(QStringLiteral("README(1)")));
    }

    void readAllFileContents()
    {
        QTemporaryDir dir;
        const QString name = dir.filePath(QStringLiteral("t.txt"));
        QFile f(name);
        QVERIFY(f.open(QFile::WriteOnly));
        f.write("été\n");
        f.close();
        QCOMPARE(QzTools::readAllFileContents(name), QStringLiteral("été\n"));
        QVERIFY(QzTools::readAllFileContents(dir.filePath(QStringLiteral("none"))).isEmpty());
        QVERIFY(QzTools::readAllFileContents(QString()).isEmpty());
    }
};

QTEST_GUILESS_MAIN(TestQzTools)
#include "tst_qztools.moc"
