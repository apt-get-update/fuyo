// What Fuyō takes from sites by itself: whose login a page gets, their icons, their search engines.
#include <QBuffer>
#include <QElapsedTimer>
#include <QImage>
#include <QPainter>
#include <QTest>

#include "fetched.h"
#include "opensearchengine.h"
#include "opensearchreader.h"
#include "passwordmanager.h"
#include "scripts.h"

class TestSites : public QObject
{
    Q_OBJECT

private:
    static QByteArray picture(int w, int h, const char *format)
    {
        QImage image(w, h, QImage::Format_RGB32);
        image.fill(Qt::red);
        QByteArray data;
        QBuffer buffer(&data);
        buffer.open(QIODevice::WriteOnly);
        image.save(&buffer, format);
        return data;
    }

private slots:
    void login()
    {
        const auto key = [](const char *url) { return PasswordManager::createHost(QUrl(url)); };
        QCOMPARE(key("https://a.test/login"), "a.test"); // as Falkon's, and the entries before
        QVERIFY(key("http://a.test/login") != key("https://a.test/login"));
        QVERIFY(key("https://a.test:8443/") != key("https://a.test/"));
    }

    void filledInItsSiteOnly()
    {
        const QString js = Scripts::completeFormData("user=%25s&pass=%252", QUrl("https://a.test:8443/x"));
        QVERIFY(js.contains("!== 'https://a.test:8443') return;"));
        QVERIFY(js.contains("user=%25s&pass=%252"));
    }

    void icon()
    {
        QCOMPARE(iconFrom(picture(64, 64, "PNG")).width(), 64);
        QVERIFY(iconFrom(picture(5000, 10, "PNG")).isNull());
        QVERIFY(iconFrom("<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'/>").isNull());
        QVERIFY(iconFrom(picture(8, 8, "BMP")).isNull());
        QVERIFY(iconFrom({}).isNull());
        QByteArray cut = picture(64, 64, "PNG");
        cut.truncate(60);
        iconFrom(cut); // no crash
    }

    void searchEngineCutShort() // each cut ends, quickly
    {
        const QByteArray xml = "<?xml version=\"1.0\"?><OpenSearchDescription xmlns=\"http://a9.com/-/spec/opensearch/1.1/\"><ShortName>A</ShortName>"
                               "<Description>a</Description><Url type=\"text/html\" template=\"https://a.test/?q={searchTerms}\">"
                               "<Param name=\"a\" value=\"b\"/></Url></OpenSearchDescription>";
        QElapsedTimer t;
        t.start();
        for (int i = 0; i <= xml.size(); ++i) {
            QBuffer buffer;
            buffer.setData(xml.left(i));
            buffer.open(QIODevice::ReadOnly);
            OpenSearchReader reader;
            std::unique_ptr<OpenSearchEngine> engine(reader.read(&buffer));
            QVERIFY(t.elapsed() < 20000);
            if (i == xml.size())
                QCOMPARE(engine->searchUrl("x").toString(), "https://a.test/?q=x&a=b");
        }
    }
};

QTEST_GUILESS_MAIN(TestSites)
#include "tst_sites.moc"
