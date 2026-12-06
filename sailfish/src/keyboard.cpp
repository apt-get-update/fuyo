#include "keyboard.h"

#include <QDBusConnection>
#include <QFile>

ContainerAdaptor::ContainerAdaptor(QObject *parent, Container *c)
    : QDBusAbstractAdaptor(parent)
    , m_c(c)
{
}

int ContainerAdaptor::activeState() const { return m_c->active ? 1 : 0; }
int ContainerAdaptor::orientation() const { return m_c->angle; }

Container::Container(const QString &path, QObject *parent)
    : QObject(parent)
{
    QFile::remove(path); // one copy runs: the last run's file goes
    m_server = new QDBusServer("unix:path=" + path, this);
    m_server->setAnonymousAuthenticationAllowed(true);
    connect(m_server, &QDBusServer::newConnection, this, [this](const QDBusConnection &c) {
        QDBusConnection conn(c);
        auto *object = new QObject(this);
        auto *adaptor = new ContainerAdaptor(object, this);
        conn.registerObject("/", object);
        m_peers.append(adaptor);
        connect(object, &QObject::destroyed, this, [this, adaptor] { m_peers.removeAll(adaptor); });
        qInfo("keyboard link: plugin connected");
    });
}

void Container::set(int newAngle, bool newActive)
{
    const bool turned = newAngle != angle, front = newActive != active;
    angle = newAngle;
    active = newActive;
    for (ContainerAdaptor *p : m_peers) {
        if (turned)
            emit p->orientationChanged(angle);
        if (front)
            emit p->activeStateChanged(active);
    }
}
