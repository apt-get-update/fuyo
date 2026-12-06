// The keyboard's link (as Ryūgin's container.go): Sailfish's Qt 6 Maliit plugin asks the app's
// container, on a private peer-to-peer D-Bus at $FLATPAK_MALIIT_CONTAINER_DBUS, which way the
// content faces and whether the app is in front. Started directly (Keel), Fuyō is its own
// container and serves that link; without one the plugin crashed as the keyboard opened.
#pragma once

#include <QDBusAbstractAdaptor>
#include <QDBusServer>
#include <QList>

class Container;

// The object "/" each plugin sees, interface org.container (the plugin's names).
class ContainerAdaptor : public QDBusAbstractAdaptor
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.container")
    Q_PROPERTY(int activeState READ activeState)
    Q_PROPERTY(int orientation READ orientation)

public:
    ContainerAdaptor(QObject *parent, Container *c);
    int activeState() const;
    int orientation() const;

public slots:
    void keyboardRect(bool, int, int, int, int) { } // Silica lays out by Qt's own

signals:
    void orientationChanged(int angle);
    void activeStateChanged(bool active);

private:
    Container *m_c;
};

// QML: keyboard.set(angle, active) as the page turns and the app comes to the front.
class Container : public QObject
{
    Q_OBJECT

public:
    explicit Container(const QString &path, QObject *parent = nullptr);
    int angle = 0;
    bool active = true;
    Q_INVOKABLE void set(int angle, bool active);

private:
    QDBusServer *m_server;
    QList<ContainerAdaptor *> m_peers;
};
