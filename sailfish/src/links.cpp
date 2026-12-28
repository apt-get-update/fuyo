#include "links.h"

#include <QStringList>
#include <QUrl>

bool openable(const QString &url)
{
    static const QStringList schemes = {"http", "https", "file", "about"};
    return schemes.contains(QUrl(url).scheme()); // QUrl gives the scheme in lower case
}

bool external(const QUrl &url)
{
    static const QStringList own = {"", "http", "https", "file", "about", "data", "blob", "javascript", "view-source", "chrome",
                                    "chrome-extension", "chrome-error", "devtools", "qrc", "abp-resource"};
    return !own.contains(url.scheme());
}

QString hostOf(const QUrl &url, bool port)
{
    const QString host = url.host(QUrl::FullyEncoded);
    return port && !host.isEmpty() && url.port() != -1 ? host + ':' + QString::number(url.port()) : host;
}
