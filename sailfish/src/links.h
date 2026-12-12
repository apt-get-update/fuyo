// The links other apps give Fuyō (Store::openUrl over D-Bus, the command line): web pages and
// local files only (a download's notification opens its file here); javascript:, data: and
// the other schemes never come in from outside.
#pragma once

#include <QString>

bool openable(const QString &url);
