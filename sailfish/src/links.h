// The links other apps give Fuyō (Store::openUrl over D-Bus, the command line): web pages and
// local files only (a download's notification opens its file here); javascript:, data: and
// the other schemes never come in from outside.
#pragma once

#include <QString>
#include <QUrl>

bool openable(const QString &url);

// A page's link that would leave Fuyō for another app (tel:, sms:, intent:): asked first.
bool external(const QUrl &url);

// A URL's host as it is shown and compared: from Qt's parser, never cut out of the text (a user name
// before "@" is no host), international names as xn--…; port: with its port, when it has one.
QString hostOf(const QUrl &url, bool port = false);
