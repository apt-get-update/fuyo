// 扶揺 Fuyō on Sailfish OS: a Silica (Keel, Qt 6) browser on QtWebEngine, after KDE's Falkon.
// Env (tests): FUYO_QML (the qml folder), FUYO_URL (open it), FUYO_SHOT (a picture of the window
// after FUYO_SHOT_AT s), FUYO_QUIT_AT (s), FUYO_PERF (the slow frames logged, fuyo.qml), FUYO_BUS
// (the D-Bus name, dragon.fuyo).
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickView>
#include <QStandardPaths>
#include <QLocale>
#include <QTimer>
#include <QTranslator>
#include <QtWebEngineQuick/qquickwebengineprofile.h>
#include <QtWebEngineQuick/qtwebenginequickglobal.h>
#include <sailfishapp.h>

#include "adblock/blocker.h"
#include "interceptor.h"
#include "links.h"
#include "store.h"
#include "touchgrip.h"

int main(int argc, char **argv)
{
    // Before the engine starts: viewport meta and overlay scrollbars (mobile pages), and fewer
    // renderer processes; hidden tabs are frozen, then discarded, by the QML (recommendedState).
    QByteArray flags = qgetenv("QTWEBENGINE_CHROMIUM_FLAGS");
    qputenv("QTWEBENGINE_CHROMIUM_FLAGS", flags + " --enable-embedded-switches --renderer-process-limit=3 --process-per-site");
    // Sailjail (firejail) already jails the app, and Chromium's own sandbox cannot start inside
    // it (its chroot fails): off there, on when run outside (the jail sets NoNewPrivs).
    QFile status("/proc/self/status");
    if (status.open(QIODevice::ReadOnly) && status.readAll().contains("NoNewPrivs:\t1"))
        qputenv("QTWEBENGINE_DISABLE_SANDBOX", "1");
    // Web processes use fuyo-webengine's library (camera, hardware video).
    QByteArray libs = qgetenv("LD_LIBRARY_PATH");
    qputenv("LD_LIBRARY_PATH", libs.isEmpty() ? "/usr/lib64/fuyo" : libs + ":/usr/lib64/fuyo");
    AdBlockResources::registerScheme();
    QtWebEngineQuick::initialize();
    QCoreApplication::setOrganizationName("dragon");
    QCoreApplication::setApplicationName("fuyo");
    QCoreApplication::setApplicationVersion(FUYO_VERSION); // fuyo.spec's, through build.sh
    QGuiApplication *app = SailfishApp::application(argc, argv);

    // One Fuyō: a link from another app while it runs goes to it over D-Bus (a second one would
    // run a second Chromium on the same data).
    QStringList links;
    for (int i = 1; i < argc; ++i) // %U
        if (!QString::fromLocal8Bit(argv[i]).startsWith('-'))
            links << QString::fromLocal8Bit(argv[i]);
    QDBusConnection bus = QDBusConnection::sessionBus();
    const QString name = qEnvironmentVariable("FUYO_BUS", "dragon.fuyo"); // dev.sh: its own
    if (!bus.registerService(name)) {
        QDBusMessage call = QDBusMessage::createMethodCall(name, "/", "dragon.fuyo", "openUrl");
        call << links;
        const QDBusMessage reply = bus.call(call, QDBus::Block, 5000);
        if (reply.type() == QDBusMessage::ReplyMessage)
            return 0;
        // No Fuyō answers (the name refused us, say): this one starts after all.
        qWarning("dbus: %s: %s", qPrintable(name), qPrintable(reply.errorMessage()));
    }
    // Sailfish's pickers (Keel's Qt 6 port of Jolla's) speak Jolla's own translations: the
    // phone's language, else their English.
    for (const QString catalog : {"sailfish_components_pickers_qt5", "sailfish_components_webview_pickers_qt5"}) {
        auto *english = new QTranslator(app), *local = new QTranslator(app);
        if (english->load(catalog + "_eng_en", "/usr/share/translations"))
            app->installTranslator(english);
        if (local->load(QLocale(), catalog, "-", "/usr/share/translations"))
            app->installTranslator(local); // the last installed is asked first
    }

    const QString data = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation); // ~/.local/share/dragon/fuyo
    // On the heap and never freed: the QML still reads them while the app ends.
    const QString qml = qEnvironmentVariable("FUYO_QML", SailfishApp::pathTo("qml").toLocalFile());
    Store &store = *new Store(data, qml + "/../data/browsedata.sql");
    AdBlocker &adblock = *new AdBlocker(data, store.settings());
    QObject::connect(&store, &Store::settingsChanged, &adblock, [&] { adblock.configure(store.settings()); });
    Interceptor &interceptor = *new Interceptor(&store, &adblock);

    // Cleared on exit, as Falkon's ClearPrivateData: what the last exit could not finish (the
    // engine writes as it ends): all the sites' data (cookies, local storage, IndexedDB,
    // service workers), the cache, the tabs' old pictures.
    const QString cache = QStandardPaths::writableLocation(QStandardPaths::CacheLocation) + "/web";
    if (store.settings()["clearOnExit"].toBool()) {
        QDir(data + "/web").removeRecursively();
        QDir(cache).removeRecursively();
        for (const QString &f : QDir(data + "/thumbs").entryList({"tab-*.jpg", "new*.png"}))
            QFile::remove(data + "/thumbs/" + f);
    } else { // the pictures of tabs no longer in the session
        QStringList keep;
        for (const QVariant &u : store.session()["urls"].toList())
            keep << QFileInfo(store.tabThumb(u.toString(), true)).fileName();
        for (const QString &f : QDir(data + "/thumbs").entryList({"tab-*.jpg"}))
            if (!keep.contains(f))
                QFile::remove(data + "/thumbs/" + f);
    }
    qmlRegisterType<TouchGrip>("Fuyo", 1, 0, "TouchGrip");
    QQuickView *view = SailfishApp::createView();

    QQuickWebEngineProfile *profile = QQuickWebEngineProfile::defaultProfile();
    profile->setOffTheRecord(false); // Qt 6's default profile keeps nothing on disk, cookies included
    profile->setStorageName("fuyo");
    profile->setPersistentStoragePath(data + "/web");
    profile->setCachePath(cache);
    profile->setPersistentCookiesPolicy(QQuickWebEngineProfile::AllowPersistentCookies);
    profile->setUrlRequestInterceptor(&interceptor);
    profile->installUrlSchemeHandler("abp-resource", new AdBlockResources(app));
    store.attach(profile); // user agent, cookies, downloads
    bus.registerObject("/", &store, QDBusConnection::ExportScriptableSlots);

    view->rootContext()->setContextProperty("store", &store);
    view->rootContext()->setContextProperty("adblock", &adblock);
    const QString start = links.isEmpty() ? qEnvironmentVariable("FUYO_URL") : links.last();
    view->rootContext()->setContextProperty("startUrl", openable(start) ? start : QString()); // links.h
    view->rootContext()->setContextProperty("perf", qEnvironmentVariableIsSet("FUYO_PERF"));
    view->setSource(QUrl::fromLocalFile(qml + "/fuyo.qml"));
    view->show();

    const QString shot = qEnvironmentVariable("FUYO_SHOT");
    if (!shot.isEmpty())
        QTimer::singleShot(qEnvironmentVariableIntValue("FUYO_SHOT_AT") * 1000, view, [view, shot] {
            view->grabWindow().save(shot);
            qInfo("shot: %s", qPrintable(shot));
        });
    if (qEnvironmentVariableIsSet("FUYO_QUIT_AT"))
        QTimer::singleShot(qEnvironmentVariableIntValue("FUYO_QUIT_AT") * 1000, app, [] { QCoreApplication::exit(0); });
    const int code = app->exec();
    // Chromium ends with the app (its cookies written, the clear-on-exit's work done): the
    // pages first, then the app; the Store and AdBlocker stay (nothing reads them now).
    store.atExit();
    adblock.stop();
    delete view;
    delete app;
    return code;
}
