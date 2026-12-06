// Every request passes here before it leaves (Chromium waits for the answer: keep it quick).
// YouTube pages and embeds go to the Invidious instance, as the desktop redirect plugin does;
// then the ad blocker (Falkon's AdBlock core) has its say.
#pragma once

#include <QWebEngineUrlRequestInterceptor>

class Store;
class AdBlocker;

class Interceptor : public QWebEngineUrlRequestInterceptor
{
public:
    Interceptor(Store *store, AdBlocker *adblock, QObject *parent = nullptr)
        : QWebEngineUrlRequestInterceptor(parent)
        , m_store(store)
        , m_adblock(adblock)
    {
    }
    void interceptRequest(QWebEngineUrlRequestInfo &info) override;

private:
    Store *m_store;
    AdBlocker *m_adblock;
};
