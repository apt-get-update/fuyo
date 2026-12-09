// The keyboard's link (as Ryūgin's container.go): Sailfish's Qt 6 Maliit plugin asks the app's
// container, on a private peer-to-peer D-Bus at $FLATPAK_MALIIT_CONTAINER_DBUS, which way the
// content faces and whether the app is in front. Started directly (Keel), Fuyō is its own
// container and serves that link; without one the plugin crashed as the keyboard opened.
// The plugin connects once, as the app starts, and waits for its answers there: served by
// QtDBus, which answers only once the app runs, it hung the start (and served after, it was
// never heard: a portrait keyboard in landscape). So a thread of its own answers it, by hand,
// as Ryūgin's goroutines do: the handshake, the object's description, its two properties.
#pragma once

#include <QObject>
#include <QString>

#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

// QML: keyboard.set(angle, active) as the page turns and the app comes to the front.
class Container : public QObject
{
    Q_OBJECT

public:
    explicit Container(const QString &path, QObject *parent = nullptr);
    Q_INVOKABLE void set(int angle, bool active);

private:
    struct Peer {
        int fd;
        std::string in; // read, not yet answered
        bool nul = false, begun = false; // the handshake's NUL byte, its BEGIN
    };
    void serve();
    bool read(Peer &p);
    void answer(Peer &p, const std::string &msg);
    void send(int fd, const std::string &data); // with m_lock held
    uint32_t serial() { return ++m_serial; }    // with m_lock held

    int m_listen = -1;
    std::mutex m_lock; // the state, the writes, the plugins heard
    int m_angle = 0;
    bool m_active = true;
    uint32_t m_serial = 0;
    std::vector<int> m_peers; // past the handshake: they hear the signals
};
