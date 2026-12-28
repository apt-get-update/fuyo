// What comes from the network, by itself, into the app's own process: never more than it may take.
#pragma once

#include <QByteArray>
#include <QImage>
#include <QNetworkReply>

// The download given up past so many bytes.
inline void limit(QNetworkReply *reply, qint64 bytes)
{
    QObject::connect(reply, &QNetworkReply::downloadProgress, reply, [reply, bytes](qint64 got, qint64) {
        if (got > bytes)
            reply->abort();
    });
}

// A site's icon, its largest picture: plain picture formats only, 1024 px and 16 pictures at most;
// else a null image.
QImage iconFrom(QByteArray data);
