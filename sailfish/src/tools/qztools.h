/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2010-2018 David Rosca <nowrep@gmail.com>
*
* This program is free software: you can redistribute it and/or modify
* it under the terms of the GNU General Public License as published by
* the Free Software Foundation, either version 3 of the License, or
* (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU General Public License for more details.
*
* You should have received a copy of the GNU General Public License
* along with this program.  If not, see <http://www.gnu.org/licenses/>.
* ============================================================ */
// « Fuyō »: only the few QzTools functions Falkon's GreaseMonkey uses.
#ifndef QZTOOLS_H
#define QZTOOLS_H

#include <QString>

#include "qzcommon.h"

class QUrl;

class QzTools
{
public:
    static QString readAllFileContents(const QString &filename);
    static QByteArray readAllFileByteContents(const QString &filename);
    static QString ensureUniqueFilename(const QString &name, const QString &appendFormat = QSL("(%1)"));
    static QString getFileNameFromUrl(const QUrl &url);
    static QString filterCharsFromFilename(const QString &name);
    // « Fuyō »: text to put between quotes, '…' or "…", in JavaScript.
    static QString escapeJsString(const QString &text);
};

#endif // QZTOOLS_H
