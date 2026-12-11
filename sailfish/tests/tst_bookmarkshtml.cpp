// Bookmarks out to Falkon's HTML format and back in (Fuyō's export to Downloads and import).
#include <QTemporaryDir>
#include <QTest>

#include "bookmarkitem.h"
#include "htmlexporter.h"
#include "htmlimporter.h"

class TestBookmarksHtml : public QObject
{
    Q_OBJECT

private:
    QTemporaryDir m_dir;

    // Exports root to a file and imports it again; the importer's root folder ("HTML Import").
    BookmarkItem *roundTrip(BookmarkItem *root)
    {
        const QString path = m_dir.filePath(QStringLiteral("bookmarks.html"));
        HtmlExporter exporter;
        exporter.setPath(path);
        if (!exporter.exportBookmarks(root) || exporter.error())
            return nullptr;

        HtmlImporter importer;
        importer.setPath(path);
        if (!importer.prepareImport())
            return nullptr;
        return importer.importBookmarks();
    }

    static BookmarkItem *url(const QString &title, const QString &address, BookmarkItem *parent)
    {
        auto *b = new BookmarkItem(BookmarkItem::Url, parent);
        b->setTitle(title);
        b->setUrl(QUrl(address));
        return b;
    }

private slots:
    void initTestCase()
    {
        QVERIFY(m_dir.isValid());
    }

    void foldersAndLinks()
    {
        BookmarkItem root(BookmarkItem::Root);
        url(QStringLiteral("KDE"), QStringLiteral("https://kde.org/"), &root);
        auto *dial = new BookmarkItem(BookmarkItem::Folder, &root);
        dial->setTitle(QStringLiteral("Speed Dial"));
        url(QStringLiteral("Jolla"), QStringLiteral("https://jolla.com/"), dial);
        auto *news = new BookmarkItem(BookmarkItem::Folder, dial);
        news->setTitle(QStringLiteral("News"));
        url(QStringLiteral("LWN"), QStringLiteral("https://lwn.net/"), news);

        std::unique_ptr<BookmarkItem> in(roundTrip(&root));
        QVERIFY(in);
        QCOMPARE(in->children().size(), 2);

        const BookmarkItem *kde = in->children().at(0);
        QCOMPARE(kde->title(), QStringLiteral("KDE"));
        QCOMPARE(kde->url(), QUrl("https://kde.org/"));

        const BookmarkItem *dialIn = in->children().at(1);
        QVERIFY(dialIn->isFolder());
        QCOMPARE(dialIn->title(), QStringLiteral("Speed Dial"));
        QCOMPARE(dialIn->children().size(), 2);
        QCOMPARE(dialIn->children().at(0)->url(), QUrl("https://jolla.com/"));
        QCOMPARE(dialIn->children().at(1)->title(), QStringLiteral("News"));
        QCOMPARE(dialIn->children().at(1)->children().at(0)->url(), QUrl("https://lwn.net/"));
    }

    void unicodeTitle()
    {
        BookmarkItem root(BookmarkItem::Root);
        url(QStringLiteral("扶揺 Fuyō — été"), QStringLiteral("https://example.org/"), &root);

        std::unique_ptr<BookmarkItem> in(roundTrip(&root));
        QVERIFY(in);
        QCOMPARE(in->children().at(0)->title(), QStringLiteral("扶揺 Fuyō — été"));
    }

    void queryStringKept()
    {
        BookmarkItem root(BookmarkItem::Root);
        url(QStringLiteral("Search"), QStringLiteral("https://search.disroot.org/search?q=a%20b&lang=fr"), &root);

        std::unique_ptr<BookmarkItem> in(roundTrip(&root));
        QVERIFY(in);
        QCOMPARE(in->children().at(0)->url(), QUrl("https://search.disroot.org/search?q=a%20b&lang=fr"));
    }

    void aboutLinksSkipped()
    {
        BookmarkItem root(BookmarkItem::Root);
        url(QStringLiteral("Blank"), QStringLiteral("about:blank"), &root);
        url(QStringLiteral("KDE"), QStringLiteral("https://kde.org/"), &root);

        std::unique_ptr<BookmarkItem> in(roundTrip(&root));
        QVERIFY(in);
        QCOMPARE(in->children().size(), 1);
        QCOMPARE(in->children().at(0)->title(), QStringLiteral("KDE"));
    }

    void missingFile()
    {
        HtmlImporter importer;
        importer.setPath(m_dir.filePath(QStringLiteral("none.html")));
        QVERIFY(!importer.prepareImport());
        QVERIFY(importer.error());
    }

    void htmlCharacters()
    {
        const QString title = QStringLiteral("Tom & Jerry <b>\"quoted\"</b>");
        const QString address = QStringLiteral("https://example.org/?a=1&b=%22x%22");
        BookmarkItem root(BookmarkItem::Root);
        auto *folder = new BookmarkItem(BookmarkItem::Folder, &root);
        folder->setTitle(QStringLiteral("R&D <old>"));
        url(title, address, folder);
        url(QStringLiteral("After"), QStringLiteral("https://after.org/"), &root);

        std::unique_ptr<BookmarkItem> in(roundTrip(&root));
        QVERIFY(in);
        QCOMPARE(in->children().size(), 2);
        BookmarkItem *f = in->children().at(0);
        QCOMPARE(f->title(), QStringLiteral("R&D <old>"));
        QCOMPARE(f->children().size(), 1);
        QCOMPARE(f->children().at(0)->title(), title);
        QCOMPARE(f->children().at(0)->url(), QUrl(address));

        QFile file(m_dir.filePath(QStringLiteral("bookmarks.html")));
        QVERIFY(file.open(QFile::ReadOnly));
        const QString html = QString::fromUtf8(file.readAll());
        QVERIFY(html.contains(QLatin1String("Tom &amp; Jerry &lt;b&gt;&quot;quoted&quot;&lt;/b&gt;")));
        QVERIFY(html.contains(QLatin1String("?a=1&amp;b=")));
    }

    // A tag never closed: the import looped forever.
    void unclosedTags()
    {
        const QString path = m_dir.filePath(QStringLiteral("broken.html"));
        QFile file(path);
        QVERIFY(file.open(QFile::WriteOnly));
        file.write("<DL><p>\n<DT><H3>Folder\n<DT><A HREF=\"https://a.org/\">A\n</DL><p>\n");
        file.close();

        HtmlImporter importer;
        importer.setPath(path);
        QVERIFY(importer.prepareImport());
        std::unique_ptr<BookmarkItem> in(importer.importBookmarks());
        QVERIFY(in);
    }

    // Other browsers' exports: entities in titles and links.
    void importEntities()
    {
        const QString path = m_dir.filePath(QStringLiteral("other.html"));
        QFile file(path);
        QVERIFY(file.open(QFile::WriteOnly));
        file.write("<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<DL><p>\n"
                   "<DT><A HREF=\"https://a.org/?x=1&amp;y=2\">Q&amp;A &#39;one&#x27; &#8364; &bogus; &#0;</A>\n"
                   "</DL><p>\n");
        file.close();

        HtmlImporter importer;
        importer.setPath(path);
        QVERIFY(importer.prepareImport());
        std::unique_ptr<BookmarkItem> in(importer.importBookmarks());
        QCOMPARE(in->children().size(), 1);
        QCOMPARE(in->children().at(0)->title(), QStringLiteral("Q&A 'one' € &bogus; &#0;"));
        QCOMPARE(in->children().at(0)->url(), QUrl(QStringLiteral("https://a.org/?x=1&y=2")));
    }
};

QTEST_GUILESS_MAIN(TestBookmarksHtml)
#include "tst_bookmarkshtml.moc"
