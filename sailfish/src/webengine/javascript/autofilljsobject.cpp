/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2015 David Rosca <nowrep@gmail.com>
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

#include "autofilljsobject.h"
#include "autofill.h"

AutoFillJsObject::AutoFillJsObject(AutoFill *autoFill, QObject *parent)
    : QObject(parent)
    , m_autoFill(autoFill)
{
}

void AutoFillJsObject::formSubmitted(const QString &frameUrl, const QString &username, const QString &password, const QByteArray &data)
{
    PageFormData formData;
    formData.username = username;
    formData.password = password;
    formData.postData = data;

    m_autoFill->saveForm(QUrl(frameUrl), formData);
}
