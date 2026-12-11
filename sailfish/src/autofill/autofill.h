/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2010-2018 David Rosca <nowrep@gmail.com>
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
#ifndef AUTOFILL_H
#define AUTOFILL_H

#include <QObject>
#include <QPointer>

#include "qzcommon.h"

class QUrl;
class QWebEnginePage;

class PasswordManager;
struct PageFormData;
struct PasswordEntry;
#include "passwordmanager.h"

struct PageFormData {
    QString username;
    QString password;
    QByteArray postData;

    bool isValid() const {
        return !password.isEmpty();
    }
};

class FALKON_EXPORT AutoFill : public QObject
{
    Q_OBJECT

public:
    explicit AutoFill(QObject* parent = nullptr);

    PasswordManager* passwordManager() const;
    // Fuyō: the two settings are given (Falkon reads them from its own settings).
    void loadSettings(bool savePasswords, bool autoComplete);

    bool isStored(const QUrl &url);
    bool isStoringEnabled(const QUrl &url);
    void blockStoringforUrl(const QUrl &url);

    QVector<PasswordEntry> getFormData(const QUrl &url);
    QVector<PasswordEntry> getAllFormData();

    void updateLastUsed(PasswordEntry &data);

    void addEntry(const QUrl &url, const QString &name, const QString &pass);
    void addEntry(const QUrl &url, const PageFormData &formData);

    void updateEntry(const QUrl &url, const QString &name, const QString &pass);
    bool updateEntry(const PasswordEntry &entry);

    void removeEntry(const PasswordEntry &entry);
    void removeAllEntries();

    // Fuyō: no WebPage. saveForm() asks through saveRequested() (Falkon: its notification bar,
    // whose answers are addEntry(), updateEntry() and blockStoringforUrl()); completePage()
    // gives the script that fills the page, to run in it.
    void saveForm(const QUrl &frameUrl, const PageFormData &formData);
    QStringList completePage(const QUrl &frameUrl, QString *script);

    QByteArray exportPasswords();
    bool importPasswords(const QByteArray &data);

Q_SIGNALS:
    void saveRequested(const QUrl &frameUrl, const PageFormData &formData, const PasswordEntry &updateData);

private:
    PasswordManager* m_manager;
    bool m_isStoring = false;
    bool m_isAutoComplete = false;

};

#endif // AUTOFILL_H
