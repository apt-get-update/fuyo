#include "interceptor.h"
#include "store.h"
#include "adblock/blocker.h"

#include <QUrlQuery>

static bool youtube(const QString &host)
{
    return host == "youtube.com" || host == "youtu.be" || host == "youtube-nocookie.com"
        || host == "www.youtube-nocookie.com" || host.endsWith(".youtube.com");
}

// The Invidious URL for a YouTube page (embeds also inside other pages), else empty.
static QUrl target(const QString &instance, const QUrl &url, bool main)
{
    QString path = url.path(), query = url.query(QUrl::FullyEncoded);
    if (!main && !path.startsWith("/embed/"))
        return {};
    if (url.host() == "youtu.be") { // share links: youtu.be/ID?t=35
        query = "v=" + path.mid(1) + (query.isEmpty() ? QString() : "&" + query);
        path = "/watch";
    } else if (path == "/results") { // YouTube search
        query = "q=" + QUrlQuery(url).queryItemValue("search_query", QUrl::FullyEncoded);
        path = "/search";
    }
    QUrl out(instance + path);
    if (!query.isEmpty())
        out.setQuery(query, QUrl::StrictMode);
    return out;
}

void Interceptor::interceptRequest(QWebEngineUrlRequestInfo &info)
{
    const QUrl url = info.requestUrl();
    const auto kind = info.resourceType();
    const bool main = kind == QWebEngineUrlRequestInfo::ResourceTypeMainFrame;
    const Store::Io io = m_store->io();
    if (youtube(url.host()) && (main || kind == QWebEngineUrlRequestInfo::ResourceTypeSubFrame)) {
        const QString &instance = io.invidious;
        if (!instance.isEmpty()) {
            const QUrl out = target(instance, url, main);
            if (out.isValid()) {
                info.redirect(out);
                return;
            }
        }
    }
    if (!main) // a page asked for by hand always opens (a $popup rule: AdBlocker::popupBlocked)
        m_adblock->intercept(info);
}
