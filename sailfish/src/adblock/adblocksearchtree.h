/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2013-2014  David Rosca <nowrep@gmail.com>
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
#ifndef ADBLOCKSEARCHTREE_H
#define ADBLOCKSEARCHTREE_H

#include <QString>
#include <QVector>

#include "qzcommon.h"

class AdBlockRule;
class AdBlockNeworkRequest;

class FALKON_EXPORT AdBlockSearchTree
{
public:
    void clear();

    bool add(const AdBlockRule* rule);
    void sort(); // once all are added, before find()
    const AdBlockRule* find(const AdBlockNeworkRequest &request, const QString &domain, const QString &urlString) const;

private:
    // « Fuyō »: the tree as one sorted list, read like a tree: the texts that start with the same
    // letters stand together, the shortest first. (A node with its own hash for each letter took
    // some 70 MB for EasyList and EasyPrivacy.)
    struct Entry {
        QString text; // shared with the rule's own
        const AdBlockRule *rule;
    };

    static QString key(const AdBlockRule *rule);
    const AdBlockRule* prefixSearch(const AdBlockNeworkRequest &request, const QString &domain,
                                    const QString &urlString, const QChar* string, int len) const;

    QVector<Entry> m_entries;
    qsizetype m_first[129] = {}; // where the texts that start with each ASCII character begin
};

#endif // ADBLOCKSEARCHTREE_H
