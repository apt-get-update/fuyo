/* ============================================================
* GreaseMonkey plugin for Falkon
* Copyright (C) 2013-2018 David Rosca <nowrep@gmail.com>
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
// « Fuyō »: Falkon's GM_Manager without its widgets (settings dialog, status bar icon, add-script
// dialog): Fuyō's QML shows the scripts (scripts()) and asks before an install (installAsked).
// The scripts go into the QML profile's userScripts (attach()); the values' object is put on
// Fuyō's web channel by the Store (jsObject()).
#ifndef GM_MANAGER_H
#define GM_MANAGER_H

#include <QObject>
#include <QStringList>
#include <QVariantList>

class QNetworkAccessManager;
class QUrl;
class QWebEngineScript;

class GM_Script;
class GM_JSObject;

class GM_Manager : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool enabled READ isEnabled WRITE setEnabled NOTIFY enabledChanged)
public:
    explicit GM_Manager(const QString &sPath, const QString &dataPath, QObject* parent = nullptr);
    ~GM_Manager();

    void attach(QObject *userScripts); // « Fuyō »: the profile's script collection; loads
    QObject *jsObject() const;          // « Fuyō »
    QNetworkAccessManager *networkManager() const; // « Fuyō »

    Q_INVOKABLE void downloadScript(const QUrl &url);
    Q_INVOKABLE void answerInstall(bool install); // « Fuyō »: the add-script dialog's answer

    // « Fuyō »: for the QML list: [{fullName, name, description, version, enabled}]
    Q_INVOKABLE QVariantList scripts() const;
    Q_INVOKABLE void setScriptEnabled(const QString &fullName, bool enabled);
    Q_INVOKABLE void removeScript(const QString &fullName);

    QString settingsPath() const;
    QString scriptsDirectory() const;
    QString pendingDirectory() const;                         // « Fuyō »
    void offer(const QString &fileName, const QUrl &from); // « Fuyō »: a script in pending/: asks
    QString requireScripts(const QStringList &urlList) const;
    QString bootstrapScript() const;
    QString valuesScript() const;

    void unloadPlugin();
    void unloadScripts();
    void loadScripts();

    bool isEnabled() const;

    QList<GM_Script*> allScripts() const;
    QList<GM_Script*> contextMenuScripts() const;
    bool containsScript(const QString &fullName) const;

    bool canRunScript(GM_Script *script) const;

    void enableScript(GM_Script* script);
    void disableScript(GM_Script* script);

    bool addScript(GM_Script* script);
    bool removeScript(GM_Script* script, const bool removeFile = true);

    void showNotification(const QString &message, const QString &title = QString());

    static bool canRunOnScheme(const QString &scheme);

Q_SIGNALS:
    void enabledChanged(bool enabled);
    void scriptsChanged();
    // « Fuyō »: from: the host it came from; sites: where it runs, empty for everywhere; files: the
    // hosts of the other scripts it loads.
    void installAsked(const QString &name, const QString &description, const QString &from, const QStringList &sites, const QStringList &files);
    void notice(const QString &message); // « Fuyō »: Falkon's desktop notification

public Q_SLOTS:
    void setEnabled(const bool enabled);

private Q_SLOTS:
    void load();
    void scriptChanged();

private:
    void insertScript(const QWebEngineScript &script); // « Fuyō »: into the QML collection
    void removeScripts(const QString &name);           // « Fuyō »
    GM_Script *find(const QString &fullName) const;   // « Fuyō »

    bool m_enabled;

    QString m_settingsPath;
    QString m_dataPath; // « Fuyō »: bootstrap.min.js, values.min.js
    QString m_bootstrapScript;
    QString m_valuesScript;

    QStringList m_disabledScripts;
    GM_JSObject *m_jsObject;
    QList<GM_Script*> m_scripts;
    QList<GM_Script*> m_contextMenuScripts;

    QObject *m_collection = nullptr;         // « Fuyō »
    QNetworkAccessManager *m_net;            // « Fuyō »
    QString m_pending; // « Fuyō »: the file downloaded, waiting for the answer
};

#endif // GM_MANAGER_H
