#include "links.h"

#include <QStringList>
#include <QUrl>

bool openable(const QString &url)
{
    static const QStringList schemes = {"http", "https", "file", "about"};
    return schemes.contains(QUrl(url).scheme()); // QUrl gives the scheme in lower case
}
