// Linked into the real Fuyō by app.sh: test_app.py's hand and eye. One command a line on the FIFO
// FUYO_DRIVER, one answer "DRV <json>" on stderr once it is done. The finger is a point of 1 px, as
// a phone's touch screen gives it: a hit area too small for a finger fails here too.
//   tap x y | hold x y | drag x1 y1 x2 y2 [up]   a finger (up: it leaves at y - 400)
//   pinch x y d1 d2   two fingers around a point, from d1 px apart to d2
//   text WORDS        committed by the keyboard (an input method); preedit WORDS: not yet
//   keyboard H        a keyboard H px high from now on: up, then as the app asks; 0: none any more
//   ime               what the keyboard is told: {enabled, digits, hidden, palette}
//   key NAME          a key: Return, Backspace, Tab...
//   front | behind    the app in front of the phone's screen, or not
//   js EXPRESSION     evaluated in fuyo.qml
//   items             what is seen: [{text or icon, x, y (its middle)}]
//   popups            the engine's own windows over the app (a list, a calendar): [[x, y, w, h]]; a
//                     finger there touches them
//   size w h | shot FILE | pixel x y (its colour) | quit
#include <QtCore>
#include <QtGui>
#include <QtQml>
#include <QtQuick>
#include <qpa/qwindowsysteminterface.h>
#include <private/qinputmethod_p.h>
#include <fcntl.h>
#include <unistd.h>

namespace {

void answer(const QJsonValue &v = true)
{
    const QByteArray json = QJsonDocument(QJsonArray{v}).toJson(QJsonDocument::Compact);
    fprintf(stderr, "DRV %s\n", json.constData());
}

QQuickView *view()
{
    for (QWindow *w : QGuiApplication::topLevelWindows())
        if (auto *v = qobject_cast<QQuickView *>(w); v && v->isVisible() && v->rootObject())
            return v;
    return nullptr;
}

QList<QWindow *> popups()
{
    QList<QWindow *> out;
    for (QWindow *w : QGuiApplication::topLevelWindows())
        if (w->isVisible() && w->transientParent() == view()) // not the cover
            out << w;
    return out;
}

void touch(QEventPoint::State state, const QList<QPointF> &fingers)
{
    static QPointingDevice *device = [] {
        auto *d = new QPointingDevice("finger", 1, QInputDevice::DeviceType::TouchScreen, QPointingDevice::PointerType::Finger,
                                      QInputDevice::Capability::Position, 5, 0);
        QWindowSystemInterface::registerInputDevice(d);
        return d;
    }();
    static QPointer<QWindow> w;
    if (state == QEventPoint::Pressed) {
        w = view();
        for (QWindow *p : popups())
            if (p->geometry().contains(view()->mapToGlobal(fingers.first()).toPoint()))
                w = p;
    }
    if (!w)
        return;
    const QRectF screen = w->screen()->geometry();
    QList<QWindowSystemInterface::TouchPoint> points;
    for (const QPointF &at : fingers) {
        QWindowSystemInterface::TouchPoint p;
        p.id = points.size() + 1;
        p.state = state;
        p.pressure = state == QEventPoint::Released ? 0 : 1;
        const QPointF global = view()->mapToGlobal(at);
        p.area = QRectF(global - QPointF(0.5, 0.5), QSizeF(1, 1));
        p.normalPosition = QPointF(global.x() / screen.width(), global.y() / screen.height());
        points << p;
    }
    QWindowSystemInterface::handleTouchEvent(w, device, points);
}

void press(QPointF at, int ms)
{
    touch(QEventPoint::Pressed, {at});
    QTimer::singleShot(ms, [at] {
        touch(QEventPoint::Released, {at});
        answer();
    });
}

void drag(QPointF from, QPointF to, bool up)
{
    touch(QEventPoint::Pressed, {from});
    const int steps = 20;
    for (int i = 1; i <= steps; ++i)
        QTimer::singleShot(i * 25, [=] { touch(QEventPoint::Updated, {from + (to - from) * i / steps}); });
    QTimer::singleShot((steps + 2) * 25, [=] {
        const QPointF end = up ? to - QPointF(0, 400) : to;
        if (up)
            touch(QEventPoint::Updated, {end});
        touch(QEventPoint::Released, {end});
        answer();
    });
}

void pinch(QPointF at, qreal from, qreal to)
{
    const auto fingers = [at](qreal apart, QEventPoint::State state) {
        touch(state, {at - QPointF(apart / 2, 0), at + QPointF(apart / 2, 0)});
    };
    fingers(from, QEventPoint::Pressed);
    const int steps = 20;
    for (int i = 1; i <= steps; ++i)
        QTimer::singleShot(i * 25, [=] { fingers(from + (to - from) * i / steps, QEventPoint::Updated); });
    QTimer::singleShot((steps + 2) * 25, [=] {
        fingers(to, QEventPoint::Released);
        answer();
    });
}

// The phone's keyboard, as Maliit's input context tells of it: its rectangle in the window.
class Keyboard : public QPlatformInputContext
{
public:
    void set(int height)
    {
        m_height = height;
        QInputMethodPrivate::get(QGuiApplication::inputMethod())->testContext = this;
        move(height > 0);
        if (!height)
            QInputMethodPrivate::get(QGuiApplication::inputMethod())->testContext = nullptr;
    }
    bool isValid() const override { return true; }
    void showInputPanel() override { move(true); }
    void hideInputPanel() override { move(false); }
    bool isInputPanelVisible() const override { return m_up; }
    QRectF keyboardRect() const override
    {
        return m_up ? QRectF(0, view()->height() - m_height, view()->width(), m_height) : QRectF();
    }

private:
    void move(bool up)
    {
        if (m_up == up)
            return;
        m_up = up;
        emitKeyboardRectChanged();
        emitInputPanelVisibleChanged();
    }
    int m_height = 0;
    bool m_up = false;
};

void input(const QString &preedit, const QString &commit)
{
    QInputMethodEvent e(preedit, {});
    e.setCommitString(commit);
    QObject *to = QGuiApplication::focusObject();
    answer(to && QCoreApplication::sendEvent(to, &e));
}

void key(const QString &name)
{
    const int k = QKeySequence(name)[0].key();
    const QString text = name.size() == 1 ? name : k == Qt::Key_Return ? "\r" : k == Qt::Key_Backspace ? "\b" : k == Qt::Key_Tab ? "\t" : "";
    QWindowSystemInterface::handleKeyEvent(view(), QEvent::KeyPress, k, Qt::NoModifier, text);
    QWindowSystemInterface::handleKeyEvent(view(), QEvent::KeyRelease, k, Qt::NoModifier, text);
    answer();
}

void look(QQuickItem *item, qreal opacity, QJsonArray *seen)
{
    opacity *= item->opacity();
    if (!item->isVisible() || opacity < 0.05)
        return;
    // A text of no width is drawn all the same, past its end: seen where its words are.
    const bool spills = item->inherits("QQuickText") && item->width() <= 0;
    const QRectF r = item->mapRectToScene(QRectF(0, 0, spills ? item->property("contentWidth").toReal() : item->width(), item->height()));
    if (!r.isEmpty() && QRectF(0, 0, item->window()->width(), item->window()->height()).contains(r.center())) {
        QJsonObject o{{"x", r.center().x()}, {"y", r.center().y()}, {"opacity", opacity}};
        if (item->inherits("QQuickText") && !item->property("text").toString().isEmpty())
            o["text"] = item->property("text").toString();
        else if (item->inherits("QQuickImage") && item->property("source").toUrl().scheme() == "image")
            o["icon"] = item->property("source").toUrl().path().mid(1);
        if (o.size() > 3)
            seen->append(o);
    }
    for (QQuickItem *child : item->childItems())
        look(child, opacity, seen);
}

void run(const QString &line)
{
    const QStringList a = line.split(' ');
    const auto at = [&a](int i) { return QPointF(a.value(i).toDouble(), a.value(i + 1).toDouble()); };
    QQuickView *v = view();
    if (!v)
        return answer(QJsonValue::Null);
    if (a[0] == "tap")
        press(at(1), 60);
    else if (a[0] == "hold")
        press(at(1), 900);
    else if (a[0] == "drag")
        drag(at(1), at(3), a.value(5) == "up");
    else if (a[0] == "pinch")
        pinch(at(1), a.value(3).toDouble(), a.value(4).toDouble());
    else if (a[0] == "text")
        input({}, line.mid(5));
    else if (a[0] == "preedit")
        input(line.mid(8), {});
    else if (a[0] == "keyboard") {
        static Keyboard keyboard;
        keyboard.set(a.value(1).toInt());
        answer();
    } else if (a[0] == "ime") {
        QInputMethodQueryEvent q(Qt::ImEnabled | Qt::ImHints);
        if (QObject *to = QGuiApplication::focusObject())
            QCoreApplication::sendEvent(to, &q);
        const auto hints = Qt::InputMethodHints(q.value(Qt::ImHints).toInt());
        // Its colours, as Maliit's input context reads them; {}: the ambience's.
        const QObject *field = QGuiApplication::focusObject();
        const QVariantMap told = field ? field->property("__inputMethodExtensions").toMap() : QVariantMap();
        answer(QJsonObject{{"enabled", q.value(Qt::ImEnabled).toBool()},
                           {"digits", bool(hints & (Qt::ImhDigitsOnly | Qt::ImhFormattedNumbersOnly | Qt::ImhPreferNumbers))},
                           {"hidden", bool(hints & Qt::ImhHiddenText)},
                           {"palette", QJsonDocument::fromJson(told["palette"].toString().toUtf8()).object()}});
    } else if (a[0] == "key")
        key(line.mid(4));
    else if (a[0] == "front" || a[0] == "behind") {
        QWindowSystemInterface::handleApplicationStateChanged(a[0] == "front" ? Qt::ApplicationActive : Qt::ApplicationInactive);
        answer();
    } else if (a[0] == "js") {
        QQmlExpression x(qmlContext(v->rootObject()), v->rootObject(), line.mid(3));
        QVariant r = x.evaluate();
        if (x.hasError())
            return answer(QJsonObject{{"error", x.error().toString()}});
        if (r.metaType() == QMetaType::fromType<QJSValue>())
            r = r.value<QJSValue>().toVariant();
        answer(QJsonValue::fromVariant(r));
    } else if (a[0] == "items") {
        QJsonArray seen;
        look(v->contentItem(), 1, &seen);
        answer(seen);
    } else if (a[0] == "popups") {
        QJsonArray out;
        for (QWindow *w : popups())
            out << QJsonArray{w->x(), w->y(), w->width(), w->height()};
        answer(out);
    } else if (a[0] == "size") {
        v->setGeometry(0, 0, a.value(1).toInt(), a.value(2).toInt());
        v->requestActivate();
        QWindowSystemInterface::handleFocusWindowChanged(v);
        answer();
    } else if (a[0] == "shot")
        answer(v->grabWindow().save(line.mid(5)));
    else if (a[0] == "pixel")
        answer(v->grabWindow().pixelColor(at(1).toPoint()).name());
    else if (a[0] == "quit") {
        answer();
        QCoreApplication::quit();
    }
}

void listen()
{
    const QString fifo = qEnvironmentVariable("FUYO_DRIVER");
    // Open for writing too, so it never ends: closed and opened again after each command, it lost
    // the one written in between.
    auto *t = QThread::create([fifo] {
        const int fd = ::open(qPrintable(fifo), O_RDWR | O_CLOEXEC);
        QByteArray in;
        char part[4096];
        for (ssize_t n; (n = ::read(fd, part, sizeof part)) > 0;) {
            in.append(part, n);
            for (qsizetype end; (end = in.indexOf('\n')) >= 0; in.remove(0, end + 1))
                QMetaObject::invokeMethod(qApp, [line = QString::fromUtf8(in.first(end))] { run(line); });
        }
    });
    t->start();
}

} // namespace

Q_COREAPP_STARTUP_FUNCTION(listen)
