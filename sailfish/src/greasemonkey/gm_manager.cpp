/* ============================================================
* GreaseMonkey plugin for Falkon
* Copyright (C) 2012-2018 David Rosca <nowrep@gmail.com>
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
#include "gm_manager.h"
#include "gm_script.h"
#include "gm_downloader.h"
#include "gm_jsobject.h"
#include "qztools.h"

#include <QDebug>
#include <QFileInfo>
#include <QNetworkAccessManager>
#include <QWebEngineScript>

#include <QTimer>
#include <QDir>
#include <QSettings>

GM_Manager::GM_Manager(const QString &sPath, const QString &dataPath, QObject* parent)
    : QObject(parent)
    , m_enabled(true)
    , m_settingsPath(sPath)
    , m_dataPath(dataPath)
    , m_jsObject(new GM_JSObject(this))
    , m_net(new QNetworkAccessManager(this))
{
}

GM_Manager::~GM_Manager() = default;

// « Fuyō »: the QML profile's collection (QQuickWebEngineScriptCollection, a private class):
// its QML calls, through the meta-object.
void GM_Manager::attach(QObject *userScripts)
{
    m_collection = userScripts;
    load();
}

QObject *GM_Manager::jsObject() const
{
    return m_jsObject;
}

QNetworkAccessManager *GM_Manager::networkManager() const
{
    return m_net;
}

void GM_Manager::insertScript(const QWebEngineScript &script)
{
    if (m_collection)
        QMetaObject::invokeMethod(m_collection, "insert", Q_ARG(QWebEngineScript, script));
}

void GM_Manager::removeScripts(const QString &name)
{
    if (!m_collection)
        return;
    QList<QWebEngineScript> found;
    QMetaObject::invokeMethod(m_collection, "find", Q_RETURN_ARG(QList<QWebEngineScript>, found), Q_ARG(QString, name));
    for (const QWebEngineScript &script : std::as_const(found)) {
        bool removed = false;
        QMetaObject::invokeMethod(m_collection, "remove", Q_RETURN_ARG(bool, removed), Q_ARG(QWebEngineScript, script));
    }
}

GM_Script *GM_Manager::find(const QString &fullName) const
{
    for (GM_Script *script : m_scripts)
        if (script->fullName() == fullName)
            return script;
    return nullptr;
}

QVariantList GM_Manager::scripts() const
{
    QVariantList out;
    for (GM_Script *script : m_scripts)
        out << QVariantMap{{"fullName", script->fullName()}, {"name", script->name()}, {"description", script->description()},
                           {"version", script->version()}, {"enabled", script->isEnabled()}};
    return out;
}

void GM_Manager::setScriptEnabled(const QString &fullName, bool enabled)
{
    if (GM_Script *script = find(fullName)) {
        if (enabled)
            enableScript(script);
        else
            disableScript(script);
        QSettings settings(m_settingsPath + QL1S("/extensions.ini"), QSettings::IniFormat);
        settings.setValue(QSL("GreaseMonkey/disabledScripts"), m_disabledScripts);
        Q_EMIT scriptsChanged();
    }
}

void GM_Manager::removeScript(const QString &fullName)
{
    removeScript(find(fullName));
}

// « Fuyō »: a script waits in pending/, where load() never looks: read, but not run, none of its
// files fetched, until the user says yes.
QString GM_Manager::pendingDirectory() const
{
    return scriptsDirectory() + QL1S("/pending");
}

void GM_Manager::answerInstall(bool install)
{
    const QString pending = std::exchange(m_pending, QString());
    if (pending.isEmpty())
        return;
    if (!install) {
        QFile::remove(pending);
        return;
    }
    const QString fileName = QzTools::ensureUniqueFilename(scriptsDirectory() + QL1C('/') + QFileInfo(pending).fileName());
    if (!QFile::rename(pending, fileName))
        return;
    auto *script = new GM_Script(this, fileName);
    if (!addScript(script)) {
        delete script;
        QFile::remove(fileName);
        return;
    }
    script->downloadRequires();
    showNotification(tr("'%1' installed successfully").arg(script->name()));
}

void GM_Manager::downloadScript(const QUrl &url)
{
    if (url.scheme() != QL1S("https")) {
        showNotification(tr("User scripts are installed from https addresses only"));
        return;
    }
    auto *downloader = new GM_Downloader(url, this);
    downloader->updateScript(QzTools::ensureUniqueFilename(pendingDirectory() + QL1C('/') + QzTools::getFileNameFromUrl(url)));
    connect(downloader, &GM_Downloader::finished, this, [=](const QString &fileName) {
        offer(fileName, downloader->url());
    });
}

// The QML asks (answerInstall()), as Falkon's GM_AddScriptDialog; one question at a time.
void GM_Manager::offer(const QString &fileName, const QUrl &from)
{
    const GM_Script script(this, fileName);
    if (script.isValid() && m_pending.isEmpty() && !containsScript(script.fullName())) {
        m_pending = fileName;
        QStringList hosts;
        for (const QString &url : script.require())
            hosts << QUrl(url).host(QUrl::FullyEncoded);
        hosts.removeDuplicates();
        const bool everywhere = script.include().contains(QSL("*")) || script.include().contains(QSL("*://*/*"));
        Q_EMIT installAsked(script.name(), script.description(), from.host(QUrl::FullyEncoded),
                            everywhere ? QStringList() : script.include(), hosts);
        return;
    }
    if (script.isValid() && m_pending.isEmpty())
        showNotification(tr("'%1' is already installed").arg(script.name()));
    QFile::remove(fileName);
}

QString GM_Manager::settingsPath() const
{
    return m_settingsPath;
}

QString GM_Manager::scriptsDirectory() const
{
    return m_settingsPath + QL1S("/greasemonkey");
}

QString GM_Manager::requireScripts(const QStringList &urlList) const
{
    QDir requiresDir(m_settingsPath + QL1S("/greasemonkey/requires"));
    if (!requiresDir.exists() || urlList.isEmpty()) {
        return {};
    }

    QSettings settings(m_settingsPath + QL1S("/greasemonkey/requires/requires.ini"), QSettings::IniFormat);
    settings.beginGroup(QSL("Files"));

    QString script;

    for (const QString &url : urlList) {
        if (settings.contains(url)) {
            QString fileName = settings.value(url).toString();
            if (!QFileInfo(fileName).isAbsolute()) {
                fileName = m_settingsPath + QL1S("/greasemonkey/requires/") + fileName;
            }
            // « Fuyō »: the script's own header alone says where it runs.
            const QString data = QzTools::readAllFileContents(fileName).trimmed().replace(QSL("==UserScript=="), QSL("== UserScript =="));
            if (!data.isEmpty()) {
                script.append(data + QL1C('\n'));
            }
        }
    }
    settings.endGroup();

    return script;
}

QString GM_Manager::bootstrapScript() const
{
    return m_bootstrapScript;
}

QString GM_Manager::valuesScript() const
{
    return m_valuesScript;
}

void GM_Manager::loadScripts()
{
    for (const auto &gmScript : std::as_const(m_scripts)) {
        if (!gmScript->isEnabled()) {
            continue; // « Fuyō »: was return (the scripts after a disabled one never loaded)
        }

        if (gmScript->startAt() == GM_Script::ContextMenu) {
            continue;
        }

        if (!canRunScript(gmScript)) {
            continue;
        }

        insertScript(gmScript->webScript());
    }
}

void GM_Manager::unloadScripts()
{
    for (const auto &gmScript : std::as_const(m_scripts)) {
        removeScripts(gmScript->fullName());
    }
}

void GM_Manager::unloadPlugin()
{
    // Save settings
    QSettings settings(m_settingsPath + QSL("/extensions.ini"), QSettings::IniFormat);
    settings.beginGroup(QSL("GreaseMonkey"));
    settings.setValue(QSL("enabled"), m_enabled);
    settings.setValue(QSL("disabledScripts"), m_disabledScripts);
    settings.endGroup();

    unloadScripts();

    for (GM_Script *gmScript : std::as_const(m_scripts)) {
        delete gmScript;
    }
    m_scripts.clear();
    m_contextMenuScripts.clear();
}

bool GM_Manager::isEnabled() const
{
    return m_enabled;
}

QList<GM_Script*> GM_Manager::allScripts() const
{
    return m_scripts;
}

QList<GM_Script*> GM_Manager::contextMenuScripts() const
{
    return m_contextMenuScripts;
}

bool GM_Manager::containsScript(const QString &fullName) const
{
    for (GM_Script* script : std::as_const(m_scripts)) {
        if (fullName == script->fullName()) {
            return true;
        }
    }

    return false;
}

bool GM_Manager::canRunScript(GM_Script *script) const
{
    if (script == nullptr) {
        return false;
    }

    if (script->runIn() == GM_Script::RunIn::IncognitoTabs) { // « Fuyō »: no private tabs
        return false;
    }

    return true;
}

void GM_Manager::enableScript(GM_Script* script)
{
    script->setEnabled(true);
    m_disabledScripts.removeOne(script->fullName());

    if (script->startAt() == GM_Script::ContextMenu) {
        m_contextMenuScripts.append(script);
    }
    else if (isEnabled() && canRunScript(script)) {
        insertScript(script->webScript());
    }
}

void GM_Manager::disableScript(GM_Script* script)
{
    script->setEnabled(false);
    m_disabledScripts.append(script->fullName());

    if (script->startAt() == GM_Script::ContextMenu) {
        m_contextMenuScripts.removeOne(script);
    }
    else {
        removeScripts(script->fullName());
    }
}

bool GM_Manager::addScript(GM_Script* script)
{
    if (!script || !script->isValid() || m_scripts.contains(script)) {
        return false;
    }

    m_scripts.append(script);
    connect(script, &GM_Script::scriptChanged, this, &GM_Manager::scriptChanged, Qt::UniqueConnection);

    if (!script->isEnabled()) { // « Fuyō »
    }
    else if (script->startAt() == GM_Script::ContextMenu) {
        m_contextMenuScripts.append(script);
    }
    else if (isEnabled() && canRunScript(script)) {
        insertScript(script->webScript());
    }

    Q_EMIT scriptsChanged();
    return true;
}

bool GM_Manager::removeScript(GM_Script* script, const bool removeFile)
{
    if (!script) {
        return false;
    }

    m_scripts.removeOne(script);

    if (script->startAt() == GM_Script::ContextMenu) {
        m_contextMenuScripts.removeOne(script);
    }
    else {
        removeScripts(script->fullName());
    }

    if (removeFile) {
        m_disabledScripts.removeOne(script->fullName());
        QFile::remove(script->fileName());
        delete script;
    }

    Q_EMIT scriptsChanged();
    return true;
}

void GM_Manager::showNotification(const QString &message, const QString &title)
{
    Q_UNUSED(title)
    Q_EMIT notice(message); // « Fuyō »: a notice in the QML
}

void GM_Manager::load()
{
    QDir gmDir(m_settingsPath + QL1S("/greasemonkey"));
    if (!gmDir.exists()) {
        gmDir.mkdir(m_settingsPath + QL1S("/greasemonkey"));
    }

    if (!gmDir.exists(QSL("requires"))) {
        gmDir.mkdir(QSL("requires"));
    }
    QDir(pendingDirectory()).removeRecursively(); // « Fuyō »: never answered
    gmDir.mkdir(QSL("pending"));

    m_bootstrapScript = QzTools::readAllFileContents(m_dataPath + QSL("/bootstrap.min.js")); // « Fuyō »: not a resource
    m_valuesScript = QzTools::readAllFileContents(m_dataPath + QSL("/values.min.js"));

    QSettings settings(m_settingsPath + QL1S("/extensions.ini"), QSettings::IniFormat);
    settings.beginGroup(QSL("GreaseMonkey"));
    m_enabled = settings.value(QSL("enabled"), m_enabled).toBool();
    m_disabledScripts = settings.value(QSL("disabledScripts"), QStringList()).toStringList();
    settings.endGroup();

    const auto fileNames = gmDir.entryList(QStringList(QSL("*.js")), QDir::Files);
    for (const QString &fileName : fileNames) {
        const QString absolutePath = gmDir.absoluteFilePath(fileName);
        auto* script = new GM_Script(this, absolutePath);

        if (!script->isValid()) {
            delete script;
            continue;
        }

        m_scripts.append(script);
        script->downloadRequires();

        if (m_disabledScripts.contains(script->fullName())) {
            script->setEnabled(false);
        }
        else if (script->startAt() == GM_Script::ContextMenu) {
            m_contextMenuScripts.append(script);
        }
        else if (isEnabled() && canRunScript(script)) {
            insertScript(script->webScript());
        }
    }

    m_jsObject->setSettingsFile(m_settingsPath + QSL("/greasemonkey/values.ini"));
    Q_EMIT scriptsChanged(); // « Fuyō »: the channel's object is the Store's to register
}

void GM_Manager::scriptChanged()
{
    auto *script = qobject_cast<GM_Script*>(sender());
    if (!script) {
        return;
    }

    removeScripts(script->fullName());
    for (const auto &cmScript : std::as_const(m_contextMenuScripts)) {
        if (cmScript->fullName() == script->fullName()) {
            m_contextMenuScripts.removeOne(cmScript);
        }
    }

    if (!script->isEnabled()) { // « Fuyō »
        return;
    }

    if (script->startAt() == GM_Script::ContextMenu) {
        m_contextMenuScripts.append(script);
    }
    else if (isEnabled() && canRunScript(script)) {
        insertScript(script->webScript());
    }
}

bool GM_Manager::canRunOnScheme(const QString &scheme)
{
    return (scheme == QLatin1String("http") || scheme == QLatin1String("https")
            || scheme == QLatin1String("data") || scheme == QLatin1String("ftp"));
}


void GM_Manager::setEnabled(const bool enabled)
{
    if (m_enabled == enabled) {
        return;
    }

    m_enabled = enabled;
    Q_EMIT enabledChanged(enabled);

    QSettings settings(m_settingsPath + QL1S("/extensions.ini"), QSettings::IniFormat);
    settings.beginGroup(QSL("GreaseMonkey"));
    settings.setValue(QSL("enabled"), m_enabled);
    settings.endGroup();

    if (m_enabled) {
        loadScripts();
    } else {
        unloadScripts();
    }
}
