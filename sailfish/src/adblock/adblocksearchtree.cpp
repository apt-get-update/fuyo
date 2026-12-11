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


AdBlockSearchTree::AdBlockSearchTree()
    : m_root(new Node)
{
}

AdBlockSearchTree::~AdBlockSearchTree()
{
    deleteNode(m_root);
}

void AdBlockSearchTree::clear()
{
    deleteNode(m_root);
    m_root = new Node;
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
    for (const QStringMatcher &m : std::as_const(rule->m_regExp->matchers))
        if (m.pattern().size() > longest.size())
            longest = m.pattern();
    return longest.size() >= 3 ? longest.toLower() : QString();
}

bool AdBlockSearchTree::add(const AdBlockRule* rule)
{
    const QString filter = key(rule);
    int len = filter.size();

    if (len <= 0) {
        return false;
    }

    Node* node = m_root;

    for (int i = 0; i < len; ++i) {
        const QChar c = filter.at(i);
        Node *next = node->children.value(c);
        if (!next) {
            next = new Node;
            next->c = c;
            node->children[c] = next;
        }
        node = next;
    }

    node->rules.append(rule);

    return true;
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
    if (len <= 0) {
        return nullptr;
    }

    QChar c = string[0];

    Node* node = m_root->children.value(c);
    if (!node) {
        return nullptr;
    }

    for (int i = 1; i < len; ++i) {
        const QChar c = (++string)[0];

        for (const AdBlockRule *rule : std::as_const(node->rules))
            if (rule->networkMatch(request, domain, urlString))
                return rule;

        node = node->children.value(c);
        if (!node) {
            return nullptr;
        }
    }

    for (const AdBlockRule *rule : std::as_const(node->rules))
        if (rule->networkMatch(request, domain, urlString))
            return rule;

    return nullptr;
}

void AdBlockSearchTree::deleteNode(AdBlockSearchTree::Node* node)
{
    if (!node) {
        return;
    }

    QHashIterator<QChar, Node*> i(node->children);
    while (i.hasNext()) {
        i.next();
        deleteNode(i.value());
    }

    delete node;
}
