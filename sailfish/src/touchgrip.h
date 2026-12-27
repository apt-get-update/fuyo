#pragma once
#include <QPointer>
#include <QQuickItem>

// The finger's hold on a selection handle (WebTab's touchHandleDelegate). The engine takes a
// handle only within the 24 px it gives it, so a finger on Sailfish's bigger one misses: this
// item, as large as a finger needs, takes the touch and passes it to the engine's own item,
// moved so that it starts on the handle; the engine then drags as it always does, in fields and
// frames too.
class TouchGrip : public QQuickItem
{
    Q_OBJECT
    Q_PROPERTY(QQuickItem *target MEMBER m_handle) // the engine's handle, in the web view

public:
    explicit TouchGrip(QQuickItem *parent = nullptr);

protected:
    void touchEvent(QTouchEvent *event) override;
    void touchUngrabEvent() override;

private:
    QPointer<QQuickItem> m_handle;
    QPointer<QQuickItem> m_page; // the engine's item, while a finger holds
    QPointF m_shift;             // from the finger, in this item's scene, to the page's point
    int m_id = -1;               // that finger
};
