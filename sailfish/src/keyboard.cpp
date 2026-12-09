#include "keyboard.h"

#include <QtGlobal>

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <poll.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <thread>
#include <unistd.h>

static_assert(Q_BYTE_ORDER == Q_LITTLE_ENDIAN, "the messages are written little-endian ('l')");

namespace {

const char *const iface = "org.container"; // the plugin's names (maliit-framework, sailfishos-flatpak fork)

// The object's description: QtDBus reads the properties from it (without it, the plugin read no
// state, took the app as not in front and dropped every turn: Ryūgin's lesson).
const char *const description = R"(<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
 <interface name="org.container">
  <property name="activeState" type="i" access="read"/>
  <property name="orientation" type="i" access="read"/>
  <method name="keyboardRect">
   <arg type="b" direction="in"/><arg type="i" direction="in"/><arg type="i" direction="in"/>
   <arg type="i" direction="in"/><arg type="i" direction="in"/>
  </method>
  <signal name="orientationChanged"><arg type="i"/></signal>
  <signal name="activeStateChanged"><arg type="b"/></signal>
 </interface>
 <interface name="org.freedesktop.DBus.Properties">
  <method name="Get"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
  <method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
 </interface>
 <interface name="org.freedesktop.DBus.Introspectable">
  <method name="Introspect"><arg type="s" direction="out"/></method>
 </interface>
</node>
)";

// D-Bus's wire format, the little of it used: each value aligned to its size from the
// message's start (a body starts on 8, so the same from the body's).
struct Out {
    std::string b;
    void align(size_t n) { b.resize((b.size() + n - 1) / n * n, '\0'); }
    void u8(uint8_t v) { b.push_back(char(v)); }
    void u32(uint32_t v) { align(4); b.append(reinterpret_cast<const char *>(&v), 4); }
    void str(const std::string &s) { u32(s.size()); b += s; b.push_back('\0'); } // s, o
    void sig(const std::string &s) { u8(s.size()); b += s; b.push_back('\0'); }  // g
    void field(uint8_t code, char type, const std::string &s) // a header field: (yv)
    {
        align(8);
        u8(code);
        sig(std::string(1, type));
        type == 'g' ? sig(s) : str(s);
    }
    void field(uint8_t code, uint32_t v) { align(8); u8(code); sig("u"); u32(v); }
};

struct In {
    const std::string &b;
    size_t at;
    void align(size_t n) { at = (at + n - 1) / n * n; }
    uint32_t u32()
    {
        align(4);
        uint32_t v = 0;
        if (at + 4 <= b.size())
            memcpy(&v, &b[at], 4);
        at += 4;
        return v;
    }
    std::string take(size_t n)
    {
        std::string s = at + n <= b.size() ? b.substr(at, n) : std::string();
        at += n + 1; // and its NUL
        return s;
    }
    std::string str() { return take(u32()); }
    std::string sig() { return at < b.size() ? take(uint8_t(b[at++])) : std::string(); }
};

// One message: type (1 call, 2 return, 3 error, 4 signal), its header fields, its body.
template<typename Fields>
std::string message(uint8_t type, uint32_t serial, const std::string &sig, const std::string &body, Fields fields)
{
    Out h;
    h.u8('l');
    h.u8(type);
    h.u8(0); // flags
    h.u8(1); // version
    h.u32(body.size());
    h.u32(serial);
    h.u32(0); // the fields' length, below
    fields(h);
    if (!sig.empty())
        h.field(8, 'g', sig);
    const uint32_t length = h.b.size() - 16;
    memcpy(&h.b[12], &length, 4);
    h.align(8);
    return h.b + body;
}

std::string variant(int v) // v: an int
{
    Out o;
    o.sig("i");
    o.u32(uint32_t(v));
    return o.b;
}

} // namespace

Container::Container(const QString &path, QObject *parent)
    : QObject(parent)
{
    const QByteArray p = path.toLocal8Bit();
    sockaddr_un addr {};
    addr.sun_family = AF_UNIX;
    if (size_t(p.size()) >= sizeof addr.sun_path)
        return;
    memcpy(addr.sun_path, p.constData(), p.size());
    unlink(p.constData()); // one copy runs: the last run's file goes
    m_listen = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (m_listen < 0 || bind(m_listen, reinterpret_cast<sockaddr *>(&addr), sizeof addr) < 0 || listen(m_listen, 4) < 0) {
        qWarning("keyboard link: %s", strerror(errno)); // the plugin finds nobody: it skips it
        return;
    }
    std::thread(&Container::serve, this).detach(); // as long as Fuyō runs
}

// The thread: plugins come, their messages are answered, they go.
void Container::serve()
{
    std::vector<Peer> peers;
    for (;;) {
        std::vector<pollfd> fds { { m_listen, POLLIN, 0 } };
        for (const Peer &p : peers)
            fds.push_back({ p.fd, POLLIN, 0 });
        if (poll(fds.data(), fds.size(), -1) < 0) {
            if (errno == EINTR)
                continue;
            return;
        }
        for (size_t i = peers.size(); i-- > 0;) {
            if (!fds[i + 1].revents || read(peers[i]))
                continue;
            std::lock_guard<std::mutex> lock(m_lock); // no signal to it as it closes
            m_peers.erase(std::remove(m_peers.begin(), m_peers.end(), peers[i].fd), m_peers.end());
            close(peers[i].fd);
            peers.erase(peers.begin() + i);
        }
        if (fds[0].revents & POLLIN) {
            const int fd = accept4(m_listen, nullptr, nullptr, SOCK_CLOEXEC);
            if (fd >= 0)
                peers.push_back({ fd, {} });
        }
    }
}

// What a plugin sent: first D-Bus's handshake (a NUL byte, then AUTH with any mechanism, the
// socket being the user's own: OK; no Unix fds; until BEGIN), then its messages. False: gone.
bool Container::read(Peer &p)
{
    char buf[4096];
    const ssize_t n = recv(p.fd, buf, sizeof buf, 0);
    if (n <= 0)
        return false;
    p.in.append(buf, n);
    if (!p.nul) {
        if (p.in[0] != '\0')
            return false;
        p.in.erase(0, 1);
        p.nul = true;
    }
    for (size_t end; !p.begun && (end = p.in.find("\r\n")) != std::string::npos;) {
        const std::string line = p.in.substr(0, end);
        p.in.erase(0, end + 2);
        std::lock_guard<std::mutex> lock(m_lock);
        if (line == "BEGIN") {
            p.begun = true;
            m_peers.push_back(p.fd);
            qInfo("keyboard link: plugin connected");
        } else if (line == "AUTH") { // which mechanisms?
            send(p.fd, "REJECTED EXTERNAL\r\n");
        } else if (line.rfind("AUTH ", 0) == 0) {
            char ok[64];
            snprintf(ok, sizeof ok, "OK %032x\r\n", unsigned(getpid())); // the server's id
            send(p.fd, ok);
        } else {
            send(p.fd, "ERROR\r\n"); // NEGOTIATE_UNIX_FD, DATA...
        }
    }
    while (p.begun && p.in.size() >= 16) {
        if (p.in[0] != 'l')
            return false; // big-endian: not from this phone
        uint32_t body, fields;
        memcpy(&body, &p.in[4], 4);
        memcpy(&fields, &p.in[12], 4);
        const size_t size = (16 + size_t(fields) + 7) / 8 * 8 + body;
        if (p.in.size() < size)
            break;
        answer(p, p.in.substr(0, size));
        p.in.erase(0, size);
    }
    return true;
}

// A call answered: the description, a property, all of them, keyboardRect (ignored: Silica lays
// out by Qt's own); else an error. Signals and returns from the plugin: nothing.
void Container::answer(Peer &p, const std::string &msg)
{
    const uint8_t type = msg[1], flags = msg[2];
    uint32_t asked, fields; // the call's serial
    memcpy(&asked, &msg[8], 4);
    memcpy(&fields, &msg[12], 4);
    std::string member;
    In r { msg, 16 };
    const size_t end = 16 + fields;
    while (r.at < end) {
        r.align(8);
        if (r.at >= end)
            break;
        const uint8_t code = msg[r.at++];
        const std::string t = r.sig();
        std::string value;
        if (t == "s" || t == "o")
            value = r.str();
        else if (t == "g")
            value = r.sig();
        else if (t == "u")
            r.u32();
        else
            return; // no such header field
        if (code == 3)
            member = value;
    }
    if (type != 1 || (flags & 1)) // not a call, or no reply wanted
        return;
    In args { msg, (end + 7) / 8 * 8 };
    std::lock_guard<std::mutex> lock(m_lock);
    const auto property = [this](const std::string &name) { return name == "orientation" ? m_angle : m_active ? 1 : 0; };
    std::string sig, body;
    if (member == "Introspect") {
        Out o;
        o.str(description);
        sig = "s", body = o.b;
    } else if (member == "Get") {
        const std::string in = args.str(), name = args.str();
        if (in != iface || (name != "orientation" && name != "activeState"))
            member.clear();
        sig = "v", body = variant(property(name));
    } else if (member == "GetAll") {
        Out o; // a{sv}: its length, then the entries from 8
        o.u32(0);
        o.align(8);
        if (args.str() == iface)
            for (const char *name : { "activeState", "orientation" }) {
                o.align(8);
                o.str(name);
                o.b += variant(property(name)); // a variant is aligned on 1: no gap
            }
        const uint32_t length = o.b.size() - 8;
        memcpy(&o.b[0], &length, 4);
        sig = "a{sv}", body = o.b;
    } else if (member != "keyboardRect" && member != "Ping") {
        member.clear();
    }
    if (member.empty()) {
        send(p.fd, message(3, serial(), "", "", [asked](Out &h) {
            h.field(4, 's', "org.freedesktop.DBus.Error.UnknownMethod");
            h.field(5, asked);
        }));
        return;
    }
    send(p.fd, message(2, serial(), sig, body, [asked](Out &h) { h.field(5, asked); }));
}

void Container::send(int fd, const std::string &data)
{
    for (size_t at = 0; at < data.size();) {
        const ssize_t n = ::send(fd, data.data() + at, data.size() - at, MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            return; // gone: its thread sees it
        at += n;
    }
}

// A turn, the app to the front or behind: each plugin hears it (its signals, not
// PropertiesChanged: what it listens for).
void Container::set(int angle, bool active)
{
    std::lock_guard<std::mutex> lock(m_lock);
    const auto signal = [this](const char *name, const char *sig, uint32_t v) {
        Out o;
        o.u32(v);
        for (int fd : m_peers)
            send(fd, message(4, serial(), sig, o.b, [name](Out &h) {
                h.field(1, 'o', "/");
                h.field(2, 's', iface);
                h.field(3, 's', name);
            }));
    };
    if (angle != m_angle)
        signal("orientationChanged", "i", uint32_t(angle));
    if (active != m_active)
        signal("activeStateChanged", "b", active ? 1 : 0);
    m_angle = angle;
    m_active = active;
}
