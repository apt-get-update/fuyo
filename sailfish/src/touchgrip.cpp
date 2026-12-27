#include "touchgrip.h"

#include <QCoreApplication>
#include <QMouseEvent>
#include <QPointingDevice>
#include <QTouchEvent>

TouchGrip::TouchGrip(QQuickItem *parent)
    : QQuickItem(parent)
{
    setAcceptTouchEvents(true);
    setKeepTouchGrab(true);
}

void TouchGrip::touchEvent(QTouchEvent *event)
{
    if (event->type() == QEvent::TouchCancel) {
        touchUngrabEvent();
        return;
    }
    if (event->type() == QEvent::TouchBegin && m_handle && m_handle->parentItem()) {
        const auto items = m_handle->parentItem()->childItems();
        for (QQuickItem *i : items)
            if (i->isVisible() && i->inherits("QtWebEngineCore::RenderWidgetHostViewQtDelegateItem"))
                m_page = i;
        if (m_page) {
            m_id = event->points().first().id();
            m_shift = m_handle->mapToItem(m_page, QPointF(m_handle->width() / 2, m_handle->height() / 2))
                      - mapToItem(m_page, event->points().first().position());
        }
    }
    if (!m_page || m_id < 0) {
        event->ignore();
        return;
    }
    event->accept();
    for (const QEventPoint &p : event->points()) {
        if (p.id() != m_id || p.state() == QEventPoint::Stationary)
            continue;
        const QEvent::Type type = p.state() == QEventPoint::Pressed ? QEvent::TouchBegin
                                : p.state() == QEventPoint::Released ? QEvent::TouchEnd : QEvent::TouchUpdate;
        if (type == QEvent::TouchEnd)
            m_id = -1;
        const QPointF at = mapToItem(m_page, p.position()) + m_shift;
        // Qt lets nobody give a QEventPoint its position but a mouse event's constructor: the
        // point is taken from one, on a device of its own (Qt keeps each device's points).
        static const QPointingDevice device("Fuyo handle", 1, QInputDevice::DeviceType::TouchScreen,
                                            QPointingDevice::PointerType::Finger, QInputDevice::Capability::Position, 1, 0);
        const QMouseEvent mouse(type == QEvent::TouchBegin ? QEvent::MouseButtonPress
                                : type == QEvent::TouchEnd ? QEvent::MouseButtonRelease : QEvent::MouseMove,
                                at, at, p.globalPosition(), type == QEvent::TouchUpdate ? Qt::NoButton : Qt::LeftButton,
                                type == QEvent::TouchEnd ? Qt::NoButton : Qt::LeftButton, event->modifiers(), &device);
        QTouchEvent moved(type, &device, event->modifiers(), mouse.points());
        moved.setTimestamp(event->timestamp());
        QCoreApplication::sendEvent(m_page, &moved);
        return; // the engine may have deleted this handle: nothing of it is read again
    }
}

// The touch taken away (a gesture of the system): the engine lets the handle go too.
void TouchGrip::touchUngrabEvent()
{
    if (m_id < 0 || !m_page)
        return;
    m_id = -1;
    QTouchEvent cancel(QEvent::TouchCancel);
    QCoreApplication::sendEvent(m_page, &cancel);
}
