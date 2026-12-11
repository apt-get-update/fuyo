#include "interceptor.h"
#include "store.h"
#include "adblock/blocker.h"

#include <QUrlQuery>

static const QStringList youtube = {"youtube.com", "youtu.be", "youtube-nocookie.com"};

// The new URL for a page (and for a YouTube embed inside another page), else empty: the rule
// of the host or of a parent; YouTube's own links translated for Invidious.
static QUrl target(const QHash<QString, QString> &rules, const QUrl &url, bool main)
{
    QString key = url.host();
    while (!key.isEmpty() && !rules.contains(key))
        key = key.section('.', 1);
    if (key.isEmpty())
        return {};
    const bool tube = youtube.contains(key);
    QString path = url.path(), query = url.query(QUrl::FullyEncoded);
    if (!main && !(tube && path.startsWith("/embed/")))
        return {};
    if (tube && url.host() == "youtu.be") { // share links: youtu.be/ID?t=35
        query = "v=" + path.mid(1) + (query.isEmpty() ? QString() : "&" + query);
        path = "/watch";
    } else if (tube && path == "/results") { // YouTube search
        query = "q=" + QUrlQuery(url).queryItemValue("search_query", QUrl::FullyEncoded);
        path = "/search";
    }
    QUrl out(rules.value(key) + path);
    if (!query.isEmpty())
        out.setQuery(query, QUrl::StrictMode);
    return out;
}

void Interceptor::interceptRequest(QWebEngineUrlRequestInfo &info)
{
    const QUrl url = info.requestUrl();
    const auto kind = info.resourceType();
    const bool main = kind == QWebEngineUrlRequestInfo::ResourceTypeMainFrame;
    if (main || kind == QWebEngineUrlRequestInfo::ResourceTypeSubFrame) {
        const QUrl out = target(m_store->io().redirects, url, main);
        if (out.isValid()) {
            info.redirect(out);
            return;
        }
    }
    // A site asked for its desktop pages: the desktop's user agent, its pages and their parts.
    const Store::Io io = m_store->io();
    if (!io.desktopSites.isEmpty() && !io.desktopAgent.isEmpty()) {
        QString host = (main ? url : info.firstPartyUrl()).host();
        while (!host.isEmpty() && !io.desktopSites.contains(host))
            host = host.section('.', 1);
        if (!host.isEmpty()) {
            info.setHttpHeader("User-Agent", io.desktopAgent);
            info.setHttpHeader("Sec-CH-UA-Mobile", "?0");
            info.setHttpHeader("Sec-CH-UA-Platform", "\"Linux\"");
        }
    }
    if (!main) // a page asked for by hand always opens (a $popup rule: AdBlocker::popupBlocked)
        m_adblock->intercept(info);
}
