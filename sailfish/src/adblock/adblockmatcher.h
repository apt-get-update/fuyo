/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2014-2017 David Rosca <nowrep@gmail.com>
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
#ifndef ADBLOCKMATCHER_H
#define ADBLOCKMATCHER_H

#include <QUrl>
#include <QVector>

#include "qzcommon.h"
#include "adblocksearchtree.h"

class AdBlockNeworkRequest;
class AdBlockRule;

// Fuyō: not tied to Falkon's AdBlockManager; update() takes the rules of every list.
class FALKON_EXPORT AdBlockMatcher
{
public:
    AdBlockMatcher() = default;
    ~AdBlockMatcher();

    const AdBlockRule* match(const AdBlockNeworkRequest &request, const QString &urlDomain, const QString &urlString) const;

    bool adBlockDisabledForUrl(const QUrl &url) const;
    bool elemHideDisabledForUrl(const QUrl &url) const;
    bool genericElemHideDisabledForUrl(const QUrl &url) const;

    QString elementHidingRules() const;
    QString elementHidingRulesForDomain(const QString &domain) const;

    QString elementRemoveRulesForDomain(const QString &domain) const;

    void update(const QVector<AdBlockRule*> &allRules);
    void clear();

private:

    QVector<AdBlockRule*> m_createdRules;
    QVector<const AdBlockRule*> m_networkExceptionRules;
    QVector<const AdBlockRule*> m_networkBlockRules;
    QVector<const AdBlockRule*> m_domainRestrictedCssRules;
    QVector<const AdBlockRule*> m_documentRules;
    QVector<const AdBlockRule*> m_elemhideRules;
    QVector<const AdBlockRule*> m_elementRemoveRules;
    QVector<const AdBlockRule*> m_generichideRules;

    QString m_elementHidingRules;
    AdBlockSearchTree m_networkBlockTree;
    AdBlockSearchTree m_networkExceptionTree;
    // « Fuyō »: the "||domain^" rules by their domain: a request looks up its host's suffixes
    // instead of trying each of these (some 100 000 in EasyList and EasyPrivacy) in turn.
    // Sorted by it (a hash took 100 bytes for each).
    QVector<const AdBlockRule*> m_networkBlockDomains;
    QVector<const AdBlockRule*> m_networkExceptionDomains;
};

#endif // ADBLOCKMATCHER_H
