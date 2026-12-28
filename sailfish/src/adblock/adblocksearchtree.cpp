/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2013-2017 David Rosca <nowrep@gmail.com>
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

#include "adblocksearchtree.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"

#include <algorithm>
#include <iterator>

void AdBlockSearchTree::clear()
{
    m_entries = {};
    std::fill(std::begin(m_first), std::end(m_first), 0);
}

// « Fuyō »: the text a rule's URLs must contain: a "contains" rule's string, or the longest
// literal piece of a wildcard rule ("/pixel/*/count?" → "/count?"), lowercase as the URLs are.
// Empty for rules the tree cannot hold: regular expressions, "match-case", rules tied to a
// domain (AdBlockMatcher's domain hash has them), pieces too short to narrow anything.
QString AdBlockSearchTree::key(const AdBlockRule *rule)
{
    if (rule->m_type == AdBlockRule::StringContainsMatchRule)
        return rule->m_matchString;
    if (rule->m_type != AdBlockRule::RegExpMatchRule || !rule->m_regExp || rule->m_caseSensitivity != Qt::CaseInsensitive
        || !rule->domainMatchString().isEmpty())
        return {};
    QString longest;
    for (const QString &piece : std::as_const(rule->m_regExp->pieces))
        if (piece.size() > longest.size())
            longest = piece;
    return longest.size() >= 3 ? longest.toLower() : QString();
}

bool AdBlockSearchTree::add(const AdBlockRule* rule)
{
    const QString text = key(rule);
    if (text.isEmpty())
        return false;
    m_entries.append({text, rule});
    return true;
}

void AdBlockSearchTree::sort()
{
    std::stable_sort(m_entries.begin(), m_entries.end(), [](const Entry &a, const Entry &b) { return a.text < b.text; });
    m_entries.squeeze();
    qsizetype i = 0;
    for (int c = 0; c < 129; ++c) {
        while (i < m_entries.size() && m_entries.at(i).text.at(0).unicode() < c)
            ++i;
        m_first[c] = i;
    }
}

const AdBlockRule* AdBlockSearchTree::find(const AdBlockNeworkRequest &request, const QString &domain, const QString &urlString) const
{
    int len = urlString.size();

    if (len <= 0) {
        return nullptr;
    }

    const QChar* string = urlString.constData();

    for (int i = 0; i < len; ++i) {
        const AdBlockRule* rule = prefixSearch(request, domain, urlString, string++, len - i);
        if (rule) {
            return rule;
        }
    }

    return nullptr;
}

const AdBlockRule* AdBlockSearchTree::prefixSearch(const AdBlockNeworkRequest &request, const QString &domain, const QString &urlString, const QChar* string, int len) const
{
    if (len <= 0 || string[0].unicode() >= 128) // the URLs are encoded: ASCII
        return nullptr;
    auto from = m_entries.cbegin() + m_first[string[0].unicode()];
    auto to = m_entries.cbegin() + m_first[string[0].unicode() + 1];
    for (int i = 1; from != to; ++i) {
        // Here every text from..to starts with the URL's i characters: those that end there match.
        for (; from != to && from->text.size() == i; ++from)
            if (from->rule->networkMatch(request, domain, urlString))
                return from->rule;
        if (i == len)
            return nullptr;
        const QChar c = string[i];
        from = std::partition_point(from, to, [i, c](const Entry &e) { return e.text.at(i) < c; });
        to = std::partition_point(from, to, [i, c](const Entry &e) { return e.text.at(i) == c; });
    }
    return nullptr;
}
