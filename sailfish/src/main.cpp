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
#include <QtWebEngineCore/qtwebenginecoreglobal.h>
#include <QtWebEngineQuick/qquickwebengineprofile.h>
#include <QtWebEngineQuick/qtwebenginequickglobal.h>
#include <dlfcn.h>
#include <sailfishapp.h>

#include "adblock/blocker.h"
#include "interceptor.h"
#include "links.h"
#include "store.h"
#include "touchgrip.h"

// The two calls of Qt's own class needed here: its header asks for GLES 3.2's, which the phone's SDK has
// not. (Not qt_gl_global_share_context(): null on Qt 6.12 where this one gives the context.)
class Q_DECL_IMPORT QOpenGLContext
{
public:
    static QOpenGLContext *globalShareContext();
    bool isValid() const;
};

// The engine draws in Qt's own OpenGL share group (Qt shows its textures as they are): without it
// the pages come out wrong. (Qt Quick's software drawing, for tests, has no OpenGL to share.)
static bool sharedGl()
{
    if (qgetenv("QT_QUICK_BACKEND") == "software")
        return true;
    if (!QCoreApplication::testAttribute(Qt::AA_ShareOpenGLContexts))
        return false;
    const QOpenGLContext *shared = QOpenGLContext::globalShareContext();
    return shared && shared->isValid();
}

// fuyo-webengine is a whole engine of Fuyō's own beside Chum's: its folder (that of the library
// loaded), for the web process, the resources and the QML module to come from there too, never
// from Chum's. Empty with the system's engine (a PC).
static QString ownEngine()
{
    Dl_info lib;
    if (!dladdr(reinterpret_cast<void *>(&qWebEngineVersion), &lib))
        return QString();
    const QString dir = QFileInfo(QString::fromLocal8Bit(lib.dli_fname)).absolutePath();
    return QFileInfo::exists(dir + "/libexec/QtWebEngineProcess") ? dir : QString();
}

int main(int argc, char **argv)
{
    // Before the engine starts: viewport meta and overlay scrollbars (mobile pages), and fewer
    // renderer processes; hidden tabs are frozen, then discarded, by the QML (recommendedState).
    QByteArray flags = qgetenv("QTWEBENGINE_CHROMIUM_FLAGS");
    // The finger comes in slower than the screen draws (90 Hz): a frame without a new position gets a
    // predicted one, else the page stops for that frame. The option as The Browser 1.6.0 (Tomasz Sterna).
    if (!flags.contains("--enable-features="))
        flags += " --enable-features=WaitForLateScrollEvents:mode/UseScrollPredictorForEmptyQueue";
    flags += " --enable-smooth-scrolling";
    // Graphics memory: Chromium takes Linux for a desktop (512 MB of page tiles, 256 MB of images);
    // these are its own limits for an Android phone.
    qputenv("QTWEBENGINE_CHROMIUM_FLAGS", flags + " --enable-embedded-switches --renderer-process-limit=3 --process-per-site"
                                                  " --force-gpu-mem-available-mb=256 --force-gpu-mem-discardable-limit-mb=128");
    // Qt's own pacing: it waits for the compositor's frame callback, then swaps at once. Keel turns it
    // off for Silica's lists (the swap waits for the screen instead); with the engine's pictures that
    // is a turn late too often. A page scrolled on the Jolla Phone, 90 Hz: 73 pictures a second and
    // 26 % late with the swap waiting, 81 and 14 % so. Before Keel, which keeps what is set.
    if (!qEnvironmentVariableIsSet("QT_WAYLAND_FORCE_NONBLOCKING_SWAP_SUPPORT"))
        qputenv("QT_WAYLAND_FORCE_NONBLOCKING_SWAP_SUPPORT", "1");
    // Sailjail (firejail) already jails the app, and Chromium's own sandbox cannot start inside
    // it (its chroot fails): off there, on when run outside (the jail sets NoNewPrivs).
    // NoNewPrivs alone is no jail: firejail's own marks too.
    QFile status("/proc/self/status");
    if (qgetenv("container") == "firejail" && QFileInfo::exists("/run/firejail/mnt")
        && status.open(QIODevice::ReadOnly) && status.readAll().contains("NoNewPrivs:\t1"))
        qputenv("QTWEBENGINE_DISABLE_SANDBOX", "1");
    const QString engine = ownEngine();
    if (!engine.isEmpty()) {
        qputenv("QTWEBENGINEPROCESS_PATH", (engine + "/libexec/QtWebEngineProcess").toLocal8Bit());
        qputenv("QTWEBENGINE_RESOURCES_PATH", (engine + "/resources").toLocal8Bit());
        qputenv("QTWEBENGINE_LOCALES_PATH", (engine + "/locales").toLocal8Bit());
    }
    AdBlockResources::registerScheme();
    // Before the application is made (sharedGl()); Keel sets it too, before its own and its booster's.
    if (!QCoreApplication::instance())
        QCoreApplication::setAttribute(Qt::AA_ShareOpenGLContexts);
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
    if (!sharedGl()) {
        qCritical("no shared OpenGL context (Qt::AA_ShareOpenGLContexts): the engine cannot draw, Fuyō stops");
        return 1;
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
    if (!engine.isEmpty())
        view->engine()->addImportPath(engine + "/qml"); // before the system's

    QQuickWebEngineProfile *profile = QQuickWebEngineProfile::defaultProfile();
    profile->setOffTheRecord(false); // Qt 6's default profile keeps nothing on disk, cookies included
    profile->setStorageName("fuyo");
    profile->setPersistentStoragePath(data + "/web");
    profile->setCachePath(cache);
    profile->setHttpCacheMaximumSize(50 * 1000 * 1000); // as Falkon's (LocalCacheSize)
    profile->setPersistentCookiesPolicy(QQuickWebEngineProfile::AllowPersistentCookies);
    profile->setUrlRequestInterceptor(&interceptor);
    profile->installUrlSchemeHandler("abp-resource", new AdBlockResources(app));
    store.attach(profile); // user agent, cookies, downloads
    bus.registerObject("/", &store, QDBusConnection::ExportScriptableSlots);

    view->rootContext()->setContextProperty("store", &store);
    view->rootContext()->setContextProperty("adblock", &adblock);
    const QString licences = "/usr/lib64/fuyo/licences.txt"; // fuyo-webengine's (the sandbox hides /usr/share/licenses)
    view->rootContext()->setContextProperty("engine", QVariantMap{ // AboutPage
        {"version", QString::fromLatin1(qWebEngineVersion())}, {"chromium", QString::fromLatin1(qWebEngineChromiumVersion())},
        {"security", QString::fromLatin1(qWebEngineChromiumSecurityPatchVersion())}, {"qt", QString::fromLatin1(qVersion())},
        {"licences", QFileInfo(licences).isReadable() ? "file://" + licences : QString()}});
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
