// The phone's services a page can reach through Fuyō, for the app tests: Sailfish's notifications,
// Transfers and share window. Every call to them is logged ("BUS <json>" on stdout), answered as
// little as the caller needs. Started by harness.py: mocks PROGRAM, which it runs on the same bus
// and follows to its end. One command a line on stdin:
//   signal ID KEY          a notification's action invoked (the user's tap: "default")
//   closed ID              a notification swept away
//   call METHOD [ARGS]     a call to Fuyō itself (dragon.fuyo /), as another app's; ARGS: JSON
#include <QtCore>
#include <QtDBus>

static void say(const QJsonObject &o)
{
    printf("BUS %s\n", QJsonDocument(o).toJson(QJsonDocument::Compact).constData());
    fflush(stdout);
}

static QVariant plain(const QVariant &v) // D-Bus's own containers, as JSON can hold them
{
    if (v.metaType() == QMetaType::fromType<QDBusVariant>())
        return plain(v.value<QDBusVariant>().variant());
    if (v.metaType() != QMetaType::fromType<QDBusArgument>())
        return v;
    const auto a = v.value<QDBusArgument>();
    if (a.currentType() == QDBusArgument::MapType) {
        QVariantMap out;
        const auto map = qdbus_cast<QVariantMap>(a);
        for (auto it = map.begin(); it != map.end(); ++it)
            out[it.key()] = plain(it.value());
        return out;
    }
    if (a.currentType() == QDBusArgument::ArrayType && a.currentSignature() == "av") {
        QVariantList out;
        for (const QVariant &x : qdbus_cast<QVariantList>(a))
            out << plain(x);
        return out;
    }
    return a.currentSignature();
}

class Services : public QDBusVirtualObject
{
public:
    QString introspect(const QString &) const override { return {}; }
    bool handleMessage(const QDBusMessage &m, const QDBusConnection &bus) override
    {
        if (m.interface() == "org.freedesktop.DBus.Introspectable")
            return false;
        QVariantList args;
        for (const QVariant &a : m.arguments())
            args << plain(a);
        static uint id = 0;
        QVariantList answer;
        if (m.member() == "Notify") {
            const uint replaced = m.arguments().value(1).toUInt();
            answer << (replaced ? replaced : ++id);
        } else if (m.member() == "createDownload")
            answer << int(++id);
        else if (m.member() == "GetCapabilities")
            answer << QStringList{"body", "actions"};
        else if (m.member() == "GetServerInformation")
            answer << "mock" << "fuyo" << "1" << "1.2";
        say({{"method", m.member()}, {"args", QJsonArray::fromVariantList(args)}, {"id", int(answer.value(0).toInt())}});
        bus.send(m.createReply(answer));
        return true;
    }
};

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QDBusConnection bus = QDBusConnection::sessionBus();
    Services services;
    bus.registerVirtualObject("/", &services, QDBusConnection::SubPath);
    for (const char *name : {"org.freedesktop.Notifications", "org.nemo.transferengine", "org.sailfishos.share"})
        if (!bus.registerService(name))
            return qCritical("mocks: no %s", name), 1;

    QProcess program;
    program.setProcessChannelMode(QProcess::ForwardedChannels);
    program.setStandardInputFile(QProcess::nullDevice());
    QObject::connect(&program, &QProcess::finished, &app, [](int code, QProcess::ExitStatus how) {
        say({{"method", "exit"}, {"args", QJsonArray{code, how == QProcess::NormalExit}}});
        QCoreApplication::exit(how == QProcess::NormalExit ? code : 1);
    });
    program.start(app.arguments().value(1), app.arguments().mid(2));

    QFile in;
    in.open(stdin, QIODevice::ReadOnly | QIODevice::Unbuffered);
    QSocketNotifier ready(0, QSocketNotifier::Read);
    QObject::connect(&ready, &QSocketNotifier::activated, &app, [&] {
        const QByteArray line = in.readLine().trimmed();
        if (line.isEmpty())
            return ready.setEnabled(false); // its end
        const QList<QByteArray> a = line.split(' ');
        const char *path = "/org/freedesktop/Notifications", *face = "org.freedesktop.Notifications";
        if (a[0] == "signal") {
            QDBusMessage s = QDBusMessage::createSignal(path, face, "ActionInvoked");
            bus.send(s << a.value(1).toUInt() << QString::fromUtf8(a.value(2)));
        } else if (a[0] == "closed") {
            QDBusMessage s = QDBusMessage::createSignal(path, face, "NotificationClosed");
            bus.send(s << a.value(1).toUInt() << 2u);
        } else if (a[0] == "call") {
            QDBusMessage c = QDBusMessage::createMethodCall(qEnvironmentVariable("FUYO_BUS"), "/", "dragon.fuyo", a.value(1));
            for (const QVariant &v : QJsonDocument::fromJson(a.mid(2).join(' ')).array().toVariantList())
                c << (v.typeId() == QMetaType::QVariantList ? QVariant(v.toStringList()) : v.typeId() == QMetaType::QString ? v : QVariant(v.toInt()));
            bus.asyncCall(c);
        }
    });
    return app.exec();
}
