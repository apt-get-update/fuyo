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
#include "adblockmatcher.h"
#include "adblocknetworkrequest.h"
#include "adblockrule.h"

#include <QHash>
#include <QRegularExpression>

AdBlockMatcher::~AdBlockMatcher()
{
    clear();
}

// « Fuyō »: a rule "selector:style(declarations)" (uBlock's, AdGuard's): its own CSS rule, out
// of the groups of hidden selectors, into *css; false for a plain selector.
static bool styleRule(const QString &selector, QString *css)
{
    static const QRegularExpression style(QSL("^(.+):style\\((.+)\\)$"));
    const auto m = style.match(selector);
    if (!m.hasMatch())
        return false;
    css->append(m.captured(1) + QLatin1Char('{') + m.captured(2) + QL1S("}\n"));
    return true;
}

// « Fuyō »: the domain rules for the host and each of its parent domains (a.b.ex.com, b.ex.com,
// ex.com, com), as AdBlockRule::isMatchingDomain() matches them.
static const AdBlockRule *matchDomains(const QMultiHash<QString, const AdBlockRule*> &rules, const AdBlockNeworkRequest &request,
                                       const QString &urlDomain, const QString &urlString)
{
    for (qsizetype from = 0; from >= 0 && from < urlDomain.size();) {
        const QString suffix = urlDomain.mid(from);
        for (auto it = rules.constFind(suffix); it != rules.cend() && it.key() == suffix; ++it)
            if (it.value()->networkMatch(request, urlDomain, urlString))
                return it.value();
        const qsizetype dot = urlDomain.indexOf(QLatin1Char('.'), from);
        from = dot < 0 ? -1 : dot + 1;
    }
    return nullptr;
}

const AdBlockRule* AdBlockMatcher::match(const AdBlockNeworkRequest &request, const QString &urlDomain, const QString &urlString) const
{
    // Exception rules
    if (m_networkExceptionTree.find(request, urlDomain, urlString))
        return nullptr;
    if (matchDomains(m_networkExceptionDomains, request, urlDomain, urlString))
        return nullptr;

    int count = m_networkExceptionRules.count();
    for (int i = 0; i < count; ++i) {
        const AdBlockRule* rule = m_networkExceptionRules.at(i);
        if (rule->networkMatch(request, urlDomain, urlString))
            return nullptr;
    }

    // Block rules
    if (const AdBlockRule* rule = m_networkBlockTree.find(request, urlDomain, urlString))
        return rule;
    if (const AdBlockRule* rule = matchDomains(m_networkBlockDomains, request, urlDomain, urlString))
        return rule;

    count = m_networkBlockRules.count();
    for (int i = 0; i < count; ++i) {
        const AdBlockRule* rule = m_networkBlockRules.at(i);
        if (rule->networkMatch(request, urlDomain, urlString))
            return rule;
    }

    return nullptr;
}

bool AdBlockMatcher::adBlockDisabledForUrl(const QUrl &url) const
{
    int count = m_documentRules.count();

    for (int i = 0; i < count; ++i)
        if (m_documentRules.at(i)->urlMatch(url))
            return true;

    return false;
}

bool AdBlockMatcher::elemHideDisabledForUrl(const QUrl &url) const
{
    if (adBlockDisabledForUrl(url))
        return true;

    int count = m_elemhideRules.count();

    for (int i = 0; i < count; ++i)
        if (m_elemhideRules.at(i)->urlMatch(url))
            return true;

    return false;
}

bool AdBlockMatcher::genericElemHideDisabledForUrl(const QUrl &url) const
{
    if (elemHideDisabledForUrl(url))
        return true;

    int count = m_generichideRules.count();

    for (int i = 0; i < count; ++i)
        if (m_generichideRules.at(i)->urlMatch(url))
            return true;

    return false;
}

QString AdBlockMatcher::elementHidingRules() const
{
    return m_elementHidingRules;
}

QString AdBlockMatcher::elementHidingRulesForDomain(const QString &domain) const
{
    QString rules, styles; // « Fuyō »: styles
    int addedRulesCount = 0;
    int count = m_domainRestrictedCssRules.count();

    for (int i = 0; i < count; ++i) {
        const AdBlockRule* rule = m_domainRestrictedCssRules.at(i);
        if (!rule->matchDomain(domain))
            continue;

        if (styleRule(rule->cssSelector(), &styles)) // « Fuyō »
            continue;
        if (Q_UNLIKELY(addedRulesCount == 1000)) {
            rules.append(rule->cssSelector());
            rules.append(QL1S("{display:none !important;}\n"));
            addedRulesCount = 0;
        }
        else {
            rules.append(rule->cssSelector() + QLatin1Char(','));
            addedRulesCount++;
        }
    }

    if (addedRulesCount != 0) {
        rules = rules.left(rules.size() - 1);
        rules.append(QL1S("{display:none !important;}\n"));
    }

    return rules + styles;
}

QString AdBlockMatcher::elementRemoveRulesForDomain(const QString& domain) const
{
    QString rules;
    int addedRulesCount = 0;
    int count = m_elementRemoveRules.count();

    for (int i = 0; i < count; ++i) {
        const AdBlockRule* rule = m_elementRemoveRules.at(i);
        if (!rule->matchDomain(domain)) {
            continue;
        }

        addedRulesCount++;

        QString ruleString = rule->cssSelector();
        ruleString.replace(QL1S("'"), QL1S("\\'"));
        ruleString.replace(QL1S("\n"), QL1S("\\n"));

        rules.append(QL1C('\'') + ruleString + QL1C('\'') + QL1C(','));
    }

    if (addedRulesCount != 0) {
        rules = rules.left(rules.size() - 1);
    }

    return rules;
}

void AdBlockMatcher::update(const QVector<AdBlockRule*> &allRules)
{
    clear();

    QHash<QString, const AdBlockRule*> cssRulesHash;
    QVector<const AdBlockRule*> exceptionCssRules;

    {
        for (const AdBlockRule* rule : allRules) {
            // Don't add internally disabled rules to cache
            if (rule->isInternalDisabled())
                continue;
            // Or unsupported ones
            if (rule->isUnsupportedRule())
                continue;

            if (rule->isCssRule()) {
                // We will add only enabled css rules to cache, because there is no enabled/disabled
                // check on match. They are directly embedded to pages.
                if (!rule->isEnabled())
                    continue;

                if (rule->isException())
                    exceptionCssRules.append(rule);
                else
                    cssRulesHash.insert(rule->cssSelector(), rule);
            }
            else if (rule->isDocument()) {
                m_documentRules.append(rule);
            }
            else if (rule->isRemoveRule()) {
                if (rule->isDomainRestricted()) {
                    m_elementRemoveRules.append(rule);
                }
            }
            else if (rule->isElemhide()) {
                m_elemhideRules.append(rule);
            }
            else if (rule->isGenerichide()) {
                m_generichideRules.append(rule);
            }
            else if (rule->isException()) {
                if (m_networkExceptionTree.add(rule))
                    continue;
                if (const QString d = rule->domainMatchString(); !d.isEmpty()) // « Fuyō »
                    m_networkExceptionDomains.insert(d.toLower(), rule);
                else
                    m_networkExceptionRules.append(rule);
            } else {
                if (m_networkBlockTree.add(rule))
                    continue;
                if (const QString d = rule->domainMatchString(); !d.isEmpty()) // « Fuyō »
                    m_networkBlockDomains.insert(d.toLower(), rule);
                else
                    m_networkBlockRules.append(rule);
            }
        }
    }

    for (const AdBlockRule* rule : std::as_const(exceptionCssRules)) {
        const AdBlockRule* originalRule = cssRulesHash.value(rule->cssSelector());

        // If we don't have this selector, the exception does nothing
        if (!originalRule)
            continue;

        AdBlockRule* copiedRule = originalRule->copy();
        copiedRule->m_options |= AdBlockRule::DomainRestrictedOption;
        copiedRule->m_blockedDomains.append(rule->m_allowedDomains);

        cssRulesHash[rule->cssSelector()] = copiedRule;
        m_createdRules.append(copiedRule);
    }

    // Apparently, excessive amount of selectors for one CSS rule is not what WebKit likes.
    // (In my testings, 4931 is the number that makes it crash)
    // So let's split it by 1000 selectors...
    int hidingRulesCount = 0;

    QString styles; // « Fuyō »
    QHashIterator<QString, const AdBlockRule*> it(cssRulesHash);
    while (it.hasNext()) {
        it.next();
        const AdBlockRule* rule = it.value();

        if (rule->isDomainRestricted()) {
            m_domainRestrictedCssRules.append(rule);
        }
        else if (styleRule(rule->cssSelector(), &styles)) { // « Fuyō »
        }
        else if (Q_UNLIKELY(hidingRulesCount == 1000)) {
            m_elementHidingRules.append(rule->cssSelector());
            m_elementHidingRules.append(QL1S("{display:none !important;} "));
            hidingRulesCount = 0;
        }
        else {
            m_elementHidingRules.append(rule->cssSelector() + QLatin1Char(','));
            hidingRulesCount++;
        }
    }

    if (hidingRulesCount != 0) {
        m_elementHidingRules = m_elementHidingRules.left(m_elementHidingRules.size() - 1);
        m_elementHidingRules.append(QL1S("{display:none !important;} "));
    }
    m_elementHidingRules.append(styles); // « Fuyō »
}

void AdBlockMatcher::clear()
{
    m_networkExceptionTree.clear();
    m_networkExceptionRules.clear();
    m_networkBlockTree.clear();
    m_networkBlockRules.clear();
    m_networkExceptionDomains.clear();
    m_networkBlockDomains.clear();
    m_domainRestrictedCssRules.clear();
    m_elementHidingRules.clear();
    m_documentRules.clear();
    m_elemhideRules.clear();
    m_elementRemoveRules.clear();
    m_generichideRules.clear();
    qDeleteAll(m_createdRules);
    m_createdRules.clear();
}
