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
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickView>
#include <QStandardPaths>
#include <QLocale>
#include <QTimer>
#include <QTranslator>
#include <memory>
#include <QtWebEngineQuick/qquickwebengineprofile.h>
#include <QtWebEngineQuick/qtwebenginequickglobal.h>
#include <sailfishapp.h>

#include "adblock/blocker.h"
#include "interceptor.h"
#include "keyboard.h"
#include "store.h"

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
    AdBlockResources::registerScheme();
    QtWebEngineQuick::initialize();
    QCoreApplication::setOrganizationName("dragon");
    QCoreApplication::setApplicationName("fuyo");
    QCoreApplication::setApplicationVersion(FUYO_VERSION); // fuyo.spec's, through build.sh
    // The keyboard's link (keyboard.h): served before the app exists, as Ryūgin does (the
    // keyboard's plugin connects as the app starts, once).
    const QString keyboardPath = QDir(qEnvironmentVariable("XDG_RUNTIME_DIR", "/tmp")).filePath("fuyo-keyboard");
    if (qEnvironmentVariableIsEmpty("FLATPAK_MALIIT_CONTAINER_DBUS"))
        qputenv("FLATPAK_MALIIT_CONTAINER_DBUS", ("unix:path=" + keyboardPath).toLocal8Bit());
    Container &keyboard = *new Container(keyboardPath);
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
    // The sites see the ambience's scheme (CSS prefers-color-scheme), dark on a dark ambience:
    // QtWebEngine 6.8 takes Qt's colour scheme, which Keel leaves unknown (light to every
    // site), so Blink's own setting instead, read as the engine starts (before the profile).
    QQuickView *view = SailfishApp::createView();
    QQmlComponent theme(view->engine());
    theme.setData("import QtQml\nimport Sailfish.Silica 1.0\n"
                  "QtObject { readonly property bool dark: Theme.colorScheme === Theme.LightOnDark }", QUrl());
    const std::unique_ptr<QObject> ambience(theme.create());
    if (ambience && ambience->property("dark").toBool())
        qputenv("QTWEBENGINE_CHROMIUM_FLAGS", qgetenv("QTWEBENGINE_CHROMIUM_FLAGS") + " --blink-settings=preferredColorScheme=0");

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

    // Fuyō's own modules first (imports/): Keel's pickers with Jolla's Downloads and File system.
    view->engine()->addImportPath(qml + "/../imports");
    // The card's close: Keel calls Qt.quit(); out of the event loop at once (as Ryūgin).
    QObject::connect(view->engine(), &QQmlEngine::quit, app, [] { QCoreApplication::exit(0); }, Qt::QueuedConnection);
    view->rootContext()->setContextProperty("store", &store);
    view->rootContext()->setContextProperty("keyboard", &keyboard);
    view->rootContext()->setContextProperty("adblock", &adblock);
    view->rootContext()->setContextProperty("startUrl", links.isEmpty() ? qEnvironmentVariable("FUYO_URL") : links.last());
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
