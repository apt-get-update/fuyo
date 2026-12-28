// User scripts: nothing of one runs, or stays, before the user's yes. No network: offer() is given
// the file as the downloader leaves it.
#include <QDir>
#include <QSettings>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>
#include <QWebEngineScript>

#include "gm_manager.h"
#include "gm_script.h"

// The profile's userScripts, as GM_Manager calls it.
class Profile : public QObject
{
    Q_OBJECT
public:
    QList<QWebEngineScript> scripts;
    Q_INVOKABLE void insert(const QWebEngineScript &s) { scripts << s; }
    Q_INVOKABLE QList<QWebEngineScript> find(const QString &name) const
    {
        QList<QWebEngineScript> out;
        for (const auto &s : scripts)
            if (s.name() == name)
                out << s;
        return out;
    }
    Q_INVOKABLE bool remove(const QWebEngineScript &s)
    {
        return scripts.removeIf([&s](const QWebEngineScript &o) { return o.name() == s.name(); }) > 0;
    }
};

class TestGreasemonkey : public QObject
{
    Q_OBJECT

private:
    struct Rig {
        QTemporaryDir dir;
        Profile profile;
        std::unique_ptr<GM_Manager> gm;
        Rig() { start(); }
        void start()
        {
            profile.scripts.clear();
            gm = std::make_unique<GM_Manager>(dir.path(), QStringLiteral("../data/greasemonkey"));
            gm->attach(&profile);
        }
        static void write(const QString &path, const QByteArray &text)
        {
            QFile f(path);
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(text);
        }
        QString pending(const QByteArray &header = "// @match https://a.test/*\n")
        {
            const QString path = gm->pendingDirectory() + "/x.user.js";
            write(path, "// ==UserScript==\n// @name X\n" + header + "// ==/UserScript==\nx()\n");
            return path;
        }
        QStringList files() const { return QDir(gm->scriptsDirectory()).entryList({"*.js"}, QDir::Files); }
    };

private slots:
    void nothingBeforeYes()
    {
        Rig rig;
        QSignalSpy asked(rig.gm.get(), &GM_Manager::installAsked);
        const QString path = rig.pending();
        rig.gm->offer(path, QUrl("https://scripts.test/x.user.js"));
        QCOMPARE(asked.size(), 1);
        QCOMPARE(asked[0][2].toString(), "scripts.test");
        QCOMPARE(asked[0][3].toStringList(), QStringList{"https://a.test/*"});
        QVERIFY(rig.profile.scripts.isEmpty() && rig.gm->scripts().isEmpty() && rig.files().isEmpty());
        QTest::qWait(1500); // the file watcher has its say too
        QVERIFY(rig.profile.scripts.isEmpty());
        rig.gm->answerInstall(false);
        QVERIFY(rig.profile.scripts.isEmpty() && rig.gm->scripts().isEmpty() && rig.files().isEmpty() && !QFile::exists(path));
        rig.gm->answerInstall(true); // an answer to nothing
        QVERIFY(rig.gm->scripts().isEmpty());
    }

    void yes()
    {
        Rig rig;
        rig.gm->offer(rig.pending(), QUrl("https://scripts.test/x.user.js"));
        rig.gm->answerInstall(true);
        QCOMPARE(rig.profile.scripts.size(), 1);
        QCOMPARE(rig.gm->scripts().size(), 1);
        QCOMPARE(rig.files().size(), 1);
        rig.start();
        QCOMPARE(rig.profile.scripts.size(), 1);
        rig.gm->removeScript("GreaseMonkeyNS/X");
        QVERIFY(rig.profile.scripts.isEmpty() && rig.gm->scripts().isEmpty() && rig.files().isEmpty());
    }

    void closedWhileAsking()
    {
        Rig rig;
        const QString path = rig.pending();
        rig.gm->offer(path, QUrl("https://scripts.test/x.user.js"));
        rig.start();
        QVERIFY(rig.gm->scripts().isEmpty() && rig.profile.scripts.isEmpty() && !QFile::exists(path));
    }

    void oneQuestionAtATime() // the second never takes the first one's answer
    {
        Rig rig;
        QSignalSpy asked(rig.gm.get(), &GM_Manager::installAsked);
        rig.gm->offer(rig.pending(), QUrl("https://a.test/x.user.js"));
        const QString other = rig.gm->pendingDirectory() + "/y.user.js";
        Rig::write(other, "// ==UserScript==\n// @name Y\n// ==/UserScript==\ny()\n");
        rig.gm->offer(other, QUrl("https://b.test/y.user.js"));
        QCOMPARE(asked.size(), 1);
        rig.gm->answerInstall(true);
        QCOMPARE(rig.gm->scripts().first().toMap()["name"].toString(), "X");
    }

    void everySite()
    {
        Rig rig;
        QSignalSpy asked(rig.gm.get(), &GM_Manager::installAsked);
        rig.gm->offer(rig.pending("// @require https://cdn.test/lib.js\n"), QUrl("https://a.test/x.user.js"));
        QVERIFY(asked[0][3].toStringList().isEmpty());
        QCOMPARE(asked[0][4].toStringList(), QStringList{"cdn.test"});
    }

    void httpRefused()
    {
        Rig rig;
        QSignalSpy asked(rig.gm.get(), &GM_Manager::installAsked), notice(rig.gm.get(), &GM_Manager::notice);
        rig.gm->downloadScript(QUrl("http://a.test/x.user.js"));
        QCOMPARE(notice.size(), 1);
        QVERIFY(asked.isEmpty());
    }

    void switchedOffStaysOff() // when its file changes, too
    {
        Rig rig;
        rig.gm->offer(rig.pending(), QUrl("https://a.test/x.user.js"));
        rig.gm->answerInstall(true);
        rig.gm->setScriptEnabled("GreaseMonkeyNS/X", false);
        QVERIFY(rig.profile.scripts.isEmpty());
        QSignalSpy changed(rig.gm->allScripts().first(), &GM_Script::scriptChanged);
        Rig::write(rig.gm->allScripts().first()->fileName(), "// ==UserScript==\n// @name X\n// ==/UserScript==\nz()\n");
        QVERIFY(changed.wait(5000));
        QVERIFY(rig.profile.scripts.isEmpty());
        rig.start();
        QVERIFY(rig.profile.scripts.isEmpty());
    }

    void requiredFileHasNoHeader()
    {
        Rig rig;
        const QString dir = rig.gm->scriptsDirectory() + "/requires/";
        Rig::write(dir + "lib.js", "// ==UserScript==\n// @match *://*/*\n// ==/UserScript==\nlib()");
        {
            QSettings ini(dir + "requires.ini", QSettings::IniFormat); // as the downloader writes it
            ini.beginGroup("Files");
            ini.setValue("https://cdn.test/lib.js", "lib.js");
        }
        const QString text = rig.gm->requireScripts({"https://cdn.test/lib.js"});
        QVERIFY(text.contains("lib()"));
        QVERIFY(!text.contains("==UserScript=="));
    }
};

QTEST_MAIN(TestGreasemonkey)
#include "tst_greasemonkey.moc"
