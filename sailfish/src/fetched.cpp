#include "fetched.h"

#include <QBuffer>
#include <QImageReader>

QImage iconFrom(QByteArray data)
{
    static const QList<QByteArray> formats = {"png", "ico", "jpeg", "jpg", "gif", "webp"};
    QBuffer buffer(&data);
    QImageReader reader(&buffer);
    QImage image;
    if (!formats.contains(reader.format()))
        return image;
    for (int i = 0; i < 16; ++i) {
        const QSize size = reader.size();
        if (!size.isValid() || size.width() > 1024 || size.height() > 1024)
            break;
        const QImage next = reader.read();
        if (next.width() > image.width())
            image = next;
        if (!reader.jumpToNextImage())
            break;
    }
    return image;
}
